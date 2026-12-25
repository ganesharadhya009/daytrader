"""Momentum of the market and of each sector, so buys in a falling one (and sells in a rising one) stand out.

Sectors are NSE's industry names for the Nifty Total Market list (about 750 shares). Momentum is worked out
from the daily NSE files: the middle share's 5-day change, and how many shares sit above their 20-day EMA.
"""
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

import bhavcopy

LIST = "https://nsearchives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"
STORE = bhavcopy.FOLDER.parent / "sectors.csv"
NONE = "Not classified"


def industry():
    """{symbol: sector}. The list is downloaded once a week; an older copy is used if NSE does not answer."""
    if not STORE.exists() or time.time() - STORE.stat().st_mtime > 7 * 86400:
        try:
            reply = requests.get(LIST, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
            reply.raise_for_status()
            if pd.read_csv(io.StringIO(reply.text)).Industry.notna().any():
                STORE.parent.mkdir(exist_ok=True)
                STORE.write_text(reply.text, encoding="utf-8")
        except (OSError, ValueError, AttributeError) as exc:
            print("sector list not updated:", type(exc).__name__, flush=True)
    if not STORE.exists():
        return {}
    table = pd.read_csv(STORE)
    return dict(zip(table.Symbol, table.Industry))


def trend(five_day, above):
    if five_day > 0 and above >= 55:
        return "UP"
    if five_day < 0 and above <= 45:
        return "DOWN"
    return "FLAT"


def verdict(side, market, sector, when=""):
    """Whether a BUY or SELL goes with the market and its sector. `side` is anything else for no trade."""
    if side not in ("BUY", "SELL"):
        return "-"
    against, along = ("DOWN", "UP") if side == "BUY" else ("UP", "DOWN")
    hits = [name for name, value in (("market", market), ("sector", sector)) if value == against]
    if hits:
        return f"AVOID: {' and '.join(hits)} {against.lower()}{when}"
    return "With trend" if along in (market, sector) else "Neutral"


def momentum(of=None, days=40):
    """(market, {sector: figures}) at the last close."""
    of = of or industry()
    paths = sorted(bhavcopy.FOLDER.glob("*.csv"))[-days:]
    if not of or len(paths) < 21:
        return {}, {}
    cols = ["SYMBOL", "SERIES", "PREV_CLOSE", "CLOSE_PRICE"]
    x = pd.concat(pd.read_csv(f, skipinitialspace=True, usecols=cols).assign(DATE=f.stem) for f in paths)
    x = x[(x.SERIES == "EQ") & x.SYMBOL.isin(of)]
    change = (x.CLOSE_PRICE / x.PREV_CLOSE).groupby([x.DATE, x.SYMBOL]).first().unstack()
    level = change.fillna(1.0).cumprod()                  # previous close is already adjusted for splits
    each = pd.DataFrame({"d1": change.iloc[-1] - 1, "d5": level.iloc[-1] / level.iloc[-6] - 1,
                         "d20": level.iloc[-1] / level.iloc[-21] - 1,
                         "above": level.iloc[-1] > level.ewm(span=20).mean().iloc[-1]})
    each = each[change.iloc[-1].notna()]

    def figures(g):
        above, five = 100 * g.above.mean(), 100 * g.d5.median()
        return {"Trend": trend(five, above), "Day %": round(float(100 * g.d1.median()), 2),
                "5 days %": round(float(five), 2), "20 days %": round(float(100 * g.d20.median()), 2),
                "Above 20 EMA %": int(round(above)), "Shares": int(len(g))}

    return figures(each), {name: figures(g) for name, g in each.groupby(each.index.map(of))}


def indices():
    """NSE's own sector indices (Nifty IT, Bank, ...) for the day, week and month."""
    def one(name):
        try:
            q = json.loads(bhavcopy.mcp_call("cm_get_index_quote", url=bhavcopy.LIVE, indexName=name))["index"]
            past = q.get("comparisons", {})
            return {"Index": name, "Level": q["last"], "Day %": q["percChange"],
                    "1 week %": past.get("oneWeekAgo", {}).get("changePct", ""),
                    "1 month %": past.get("oneMonthAgo", {}).get("changePct", "")}
        except (OSError, ValueError, KeyError):
            return None

    try:
        reply = json.loads(bhavcopy.mcp_call("cm_get_live_indices", url=bhavcopy.LIVE, group="sectoral"))
        names = [i["indexName"] for i in reply["indices"]["sectoral"]]
    except (OSError, ValueError, KeyError):
        return []
    with ThreadPoolExecutor(6) as pool:
        return [r for r in pool.map(one, names) if r]


def report():
    """Everything the dashboard needs."""
    of = industry()
    market, sectors = momentum(of)
    rows = sorted(({"Sector": k, **v} for k, v in sectors.items()), key=lambda r: -r["5 days %"])
    for r in rows:
        r["BUY check"] = verdict("BUY", market["Trend"], r["Trend"])
        r["SELL check"] = verdict("SELL", market["Trend"], r["Trend"])
    return {"market": market, "rows": rows, "of": of, "indices": indices()}


def note(symbol, side, of, market, sectors):
    """One line for a Telegram message."""
    if not market:
        return ""
    name = of.get(symbol, NONE)
    own = sectors.get(name, {}).get("Trend", "")
    return f"Sector {name}{f' ({own})' if own else ''} | {verdict(side, market['Trend'], own)}"

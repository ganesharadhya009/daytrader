"""Keeps reports/<day>/live.js up to date; the dashboard's Live tab reads it.

    python reports/live_board.py                                             # 09:16 to 15:30
    python reports/live_board.py --replay 2026-12-24 --session 2026-12-28    # one pass on a past day

Prices: NSE cm-market, about every minute. Candles and volume: Yahoo 15m, every 3 minutes.
It places no orders. Entry rule: the same as the Telegram alerts.
"""
import argparse
import datetime
import json
import statistics
import string
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import daily_telegram as tg
import sectors
from live_alerts import VOLUME_X, find_entry, ist_now
from shortlist import HERE, bhavcopy, nse, to_ist
from petalix_scanner.data_provider import download_batch
from petalix_scanner.indicators import rsi


def tracked(folder):
    """(tab, symbol, side, entry level) for everything the morning scan listed."""
    out = []
    for tab, name, column in (("summary", "shortlist.csv", "Entry"), ("petalix", "petalix_watchlist.csv", "Break level"),
                              ("daytrader", "daytrader_plan.csv", "Entry")):
        path = folder / name
        if not path.exists():
            continue
        for r in pd.read_csv(path).to_dict("records"):
            if tab == "daytrader" and r.get("Action") != "BUY":
                continue
            level = pd.to_numeric(r.get(column), errors="coerce")
            if level > 0:
                out.append((tab, r["Symbol"], r.get("Side", "BUY") if tab != "daytrader" else "BUY", float(level)))
    return out


def quotes(symbols, day):
    """(last price, day's opening price) by symbol from NSE. One call returns at most 500, so ask letter by letter."""
    def one(prefix):
        try:
            reply = bhavcopy.mcp_call("cm_get_equity_stocks", url=bhavcopy.LIVE, limit=500, symbolFilter=prefix)
            return json.loads(reply)["stocks"]
        except (OSError, ValueError, KeyError):
            return []

    wanted = set(symbols)
    letters = sorted({s[0] for s in wanted if s[0] in string.ascii_uppercase + string.digits})
    with ThreadPoolExecutor(6) as pool:
        return {r["symbol"]: (float(r["lastTradedPrice"]), float(r.get("openPrice") or 0), float(r.get("perChange") or 0))
                for part in pool.map(one, letters) for r in part
                if r["symbol"] in wanted and r.get("series") == "EQ"
                and str(r.get("latestTimestamp", "")).startswith(day.isoformat())}     # not an earlier day's


def nifty_change():
    try:
        reply = bhavcopy.mcp_call("cm_get_index_quote", url=bhavcopy.LIVE, indexName="NIFTY 50")
        return float(json.loads(reply)["index"]["percChange"])
    except (OSError, ValueError, KeyError):
        return None


def candles(symbols):
    out = {}
    for i in range(0, len(symbols), 100):
        try:
            out.update(download_batch([nse.yahoo(s) for s in symbols[i:i + 100]], "15m", "5d"))
        except Exception as exc:          # Yahoo can fail a batch; keep the others
            print("candles failed:", type(exc).__name__, flush=True)
    return out


def evaluate(symbol, side, level, frame, day, now, price, nifty, opened=0):
    """One row of the board: where this share stands against its plan."""
    way = 1 if side == "BUY" else -1
    row = {"Symbol": symbol, "Side": side, "Status": "WAITING", "Signal": "-", "Price": price, "Open": opened or "", "Entry": level,
           "Triggered": "", "Buy/Sell at": "", "SL": "", "Target 1": "", "Target 2": "", "Volume x": "", "Checks": ""}
    if opened and way * (opened - level) > 0:        # known from the first quote, before any candle
        row["Status"] = "SKIPPED: opened past entry"
        return row
    if frame is None:
        row["Status"] = "NO DATA"
        return row
    x = to_ist(frame).dropna(subset=["High", "Low", "Close"])
    x = x[x.index <= now]
    today = x[x.index.date == day]
    if today.empty:
        return row
    if not opened:
        row["Open"] = round(float(today["Open"].iloc[0]), 2)
    if price is None:
        row["Price"] = price = round(float(today["Close"].iloc[-1]), 2)
    closed = today[today.index + pd.Timedelta(minutes=15) <= now]
    average = x["Volume"].rolling(20).mean().shift(1)
    hit = find_entry(frame, {"Symbol": symbol, "Side": side, "Break level": level}, day, now)
    bar = hit["start"] if hit else closed.index[-1] if len(closed) else None
    if bar is not None:
        upto = today[today.index <= bar]
        volume = float(x["Volume"].loc[bar] / average.loc[bar]) if average.loc[bar] > 0 else 0.0
        vwap = float((upto[["High", "Low", "Close"]].mean(axis=1) * upto["Volume"]).sum() / (upto["Volume"].sum() or 1))
        strength = float(rsi(x["Close"].loc[:bar], 14).iloc[-1])
        marks = [("Volume", volume >= VOLUME_X), ("VWAP", way * (float(upto["Close"].iloc[-1]) - vwap) > 0),
                 ("RSI", strength < 75 if way == 1 else strength > 25)]
        if nifty is not None:
            marks.append(("Nifty", way * nifty >= -0.3))
        row["Volume x"] = round(volume, 1)
        row["Checks"] = " ".join(f"{name}{chr(10003) if ok else chr(10007)}" for name, ok in marks)
    if not hit:
        furthest = float(today["High"].max() if way == 1 else today["Low"].min())
        if way * (float(today["Open"].iloc[0]) - level) > 0:
            row["Status"] = "SKIPPED: opened past entry"
            return row
        if (way * (closed["Close"] - level) > 0).any():
            row["Status"] = "CLOSED PAST, LOW VOLUME"
        elif way * (furthest - level) > 0 or way * (price - level) > 0:
            row["Status"] = "TOUCHED: wait for close"
        if now.strftime("%H:%M") >= "15:00":
            row["Status"] = "NO TRADE"
        return row
    stop, first, second = hit["stop"], hit["target"], hit["target2"]
    row.update({"Signal": side, "Triggered": hit["time"], "Buy/Sell at": hit["entry"], "SL": stop,
                "Target 1": first, "Target 2": second})
    after = today[(today.index > hit["start"]) & (today.index.strftime("%H:%M") < "15:00")]
    steps = [(float(b["Low"]), float(b["High"])) for _, b in after.iterrows()]
    if now.strftime("%H:%M") < "15:00":
        steps.append((price, price))
    reached = False
    for low, high in steps:
        if (low <= stop) if way == 1 else (high >= stop):      # the stop counts first
            row["Status"] = "TARGET 1 HIT, then SL" if reached else "SL HIT"
            return row
        if (high >= second) if way == 1 else (low <= second):
            row["Status"] = "TARGET 2 HIT"
            return row
        if (high >= first) if way == 1 else (low <= first):
            reached = True
    over = now.strftime("%H:%M") >= "15:00"
    row["Status"] = "TARGET 1 HIT" if reached else "CLOSED 15:00" if over else "OPEN"
    return row


def today_trend(changes):
    middle = statistics.median(changes) if changes else 0.0
    return "DOWN" if middle <= -0.5 else "UP" if middle >= 0.5 else "FLAT"


def add_sector(row, mood, prices):
    """Sector, its momentum (last close and today) and whether the trade goes against either."""
    of, market, groups = mood
    name = of.get(row["Symbol"], sectors.NONE)
    own = groups.get(name, {}).get("Trend", "")
    peers = [v[2] for s, v in prices.items() if of.get(s) == name]
    check = sectors.verdict(row["Side"], market.get("Trend"), own)
    if not check.startswith("AVOID"):
        now = sectors.verdict(row["Side"], today_trend([v[2] for s, v in prices.items() if s in of]),
                              today_trend(peers), " today")
        check = now if now.startswith("AVOID") else check
    first = {k: row[k] for k in ("Symbol", "Side", "Status")}
    return {**first, "Trend check": check, "Sector": name, "Sector trend": own,
            "Sector today %": round(statistics.median(peers), 2) if peers else "", **row}


def market_now(mood, prices):
    """Every quote, today's move of each sector and of the market, and NSE's sector indices."""
    of = mood[0]
    moves = {}
    for symbol, quote in prices.items():
        if symbol in of:
            moves.setdefault(of[symbol], []).append(quote[2])
    every = [m for group in moves.values() for m in group]
    try:
        reply = json.loads(bhavcopy.mcp_call("cm_get_live_indices", url=bhavcopy.LIVE, group="sectoral"))
        index = {i["indexName"]: [i["last"], i["percChange"]] for i in reply["indices"]["sectoral"]} if prices else {}
    except (OSError, ValueError, KeyError):
        index = {}
    return {"q": {s: [v[0], v[2]] for s, v in prices.items()},
            "sectors": {name: round(statistics.median(m), 2) for name, m in moves.items()},
            "market": round(statistics.median(every), 2) if every else None, "indices": index}


def publish(folder, items, frames, prices, day, now, nifty, replay, mood):
    rows = [{"tab": tab, **evaluate(symbol, side, level, frames.get(nse.yahoo(symbol)), day, now,
                                    price=prices.get(symbol, (None, 0))[0], nifty=nifty,
                                    opened=prices.get(symbol, (None, 0))[1])} for tab, symbol, side, level in items]
    rows = [{"tab": r["tab"], **add_sector({k: v for k, v in r.items() if k != "tab"}, mood, prices)} for r in rows]
    data = {"day": day.isoformat(), "updated": ist_now().strftime("%Y-%m-%d %H:%M:%S"), "replay": replay,
            "nifty": nifty, "rows": rows,
            **market_now(mood, {} if replay else prices)}
    temp = folder / "live.tmp"
    temp.write_text("window.LIVE=" + json.dumps(data).replace("NaN", "null") + ";", encoding="utf-8")
    temp.replace(folder / "live.js")
    (HERE / "live.js").write_bytes((folder / "live.js").read_bytes())     # for the fixed dashboard page
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", help="YYYY-MM-DD: one pass over that day's candles")
    ap.add_argument("--session", help="scan folder (default: today)")
    a = ap.parse_args()
    tg.stay_awake()
    day = datetime.date.fromisoformat(a.replay) if a.replay else ist_now().date()
    if day.weekday() >= 5 or day.isoformat() in nse.NSE_HOLIDAYS:
        print(f"{day}: market closed")
        return
    folder = HERE / (a.session or day.isoformat())
    items = tracked(folder)
    if not items:
        print(f"Nothing to track in {folder}: has the morning scan run?")
        return
    symbols = sorted({i[1] for i in items})
    of = sectors.industry()
    mood = (of, *sectors.momentum(of))
    files = sorted(bhavcopy.FOLDER.glob("*.csv"))     # every share, so all dashboard tables can show today's price
    listed = pd.read_csv(files[-1], skipinitialspace=True, usecols=["SYMBOL", "SERIES"]) if files else None
    watched = sorted(set(symbols) | set(of) | (set(listed.SYMBOL[listed.SERIES == "EQ"]) if files else set()))
    if a.replay:
        now = pd.Timestamp(f"{day} 15:00", tz="Asia/Kolkata")
        rows = publish(folder, items, candles(symbols), {}, day, now, None, True, mood)
        print(pd.DataFrame(rows).groupby(["tab", "Status"]).size().to_string())
        return
    frames, fetched = {}, 0.0
    while ist_now().strftime("%H:%M") <= "15:30":
        started = time.time()
        try:
            if started - fetched >= 180:
                frames.update(candles(symbols))
                fetched = started
            now = pd.Timestamp(ist_now(), tz="Asia/Kolkata")
            prices = quotes(watched, day) if now.strftime("%H:%M") >= "09:15" else {}
            publish(folder, items, frames, prices, day, now, nifty_change(), False, mood)
        except Exception as exc:          # one bad pass must not stop the board for the day
            print("pass failed:", type(exc).__name__, exc, flush=True)
        time.sleep(max(5, 60 - (time.time() - started)))


if __name__ == "__main__":
    main()

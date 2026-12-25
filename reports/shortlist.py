"""Morning filter: rank the watchlist with volume, news, results and bulk deals.

    python reports/shortlist.py --session 2026-12-28

Reads reports/<session>/petalix_watchlist.csv, writes shortlist.csv and shortlist.html.
The score is a plain checklist. It has not been backtested.
"""
import argparse
import datetime
import html
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / "day-trader-skill-nse"
PAPER = HERE / "paper"            # the skill tools keep their trader/ folder here
sys.path[:0] = [str(SKILL / "trader-common"), str(SKILL / "trader-deals"),
                str(HERE.parent / "petalix_nse_mtf_scanner")]

import bhavcopy  # noqa: E402
import deals  # noqa: E402
import nse  # noqa: E402,F401  (re-exported for live_alerts)
from petalix_scanner.indicators import atr  # noqa: E402
from petalix_scanner.market import round_tick, to_ist  # noqa: E402

MIN_TURNOVER_CR = 25              # "good volume": 20-day average traded value
CANDIDATES, KEEP_BUY, KEEP_SELL = 30, 8, 4
EVENT_WORDS = ("financial result", "board meeting", "results")


def skill(*args):
    """Run one skill tool inside reports/paper and return its stdout."""
    PAPER.mkdir(exist_ok=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    try:
        return subprocess.run([sys.executable, str(SKILL / args[0]), *args[1:]], cwd=PAPER, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=600).stdout
    except subprocess.TimeoutExpired:
        return ""


def as_json(text):
    start = text.find("{")
    try:
        return json.loads(text[start:]) if start >= 0 else {}
    except ValueError:
        return {}


def gather(symbols):
    """(news by symbol, profit YoY by symbol, net bulk/block quantity by symbol, missing sources)."""
    skill("trader-scanner/scan.py", "universe")     # company names for the news search
    reply = as_json(skill("trader-news/news.py", "--tickers", *symbols, "--hours", "72", "--no-moves",
                          "--dry-run", "--json"))
    news = {}
    for item in reply.get("items", []):
        for symbol in item.get("touches", []):
            news.setdefault(symbol, []).append(item)
    missing = []
    if not reply or reply.get("notes"):
        missing.append("some news or announcements")

    facts = as_json(skill("trader-analyst/facts.py", *symbols, "--json"))
    profit = {s: next((r["net_income_yoy_pct"] for r in rows if r["net_income_yoy_pct"] is not None), None)
              for s, rows in facts.items()}
    if not facts:
        missing.append("results")

    net = {}
    for kind in ("bulk", "block"):
        try:
            for r in deals.parse(deals.load(kind), kind):
                net[r["symbol"]] = net.get(r["symbol"], 0) + (r["qty"] if r["side"] == "BUY" else -r["qty"])
        except OSError:
            missing.append(f"{kind} deals")
    return news, profit, net, missing


def score(row, agreed, news, profit, net):
    """Points and the reasons, so every pick can be read and argued with."""
    side = 1 if row["Side"] == "BUY" else -1
    points, notes = 0, []
    if agreed:
        points += 2
        notes.append("both scanners")
    if row["Vol x"] >= 1.5:
        points += 2
        notes.append(f"volume {row['Vol x']}x")
    elif row["Vol x"] < 0.7:
        points -= 1
        notes.append("thin volume yesterday")
    if 0 <= row["Away %"] <= 1.0:
        points += 2
        notes.append("close to level")
    elif row["Away %"] > 3:
        points -= 1
        notes.append("far from level")
    growth = profit.get(row["Symbol"])
    if growth is not None:
        points += 1 if growth * side > 0 else -1
        notes.append(f"profit {growth:+.0f}% YoY")
    deal = net.get(row["Symbol"], 0)
    if deal:
        points += 1 if deal * side > 0 else -1
        notes.append("bulk deals net " + ("bought" if deal > 0 else "sold"))
    items = news.get(row["Symbol"], [])
    if any(w in (i.get("title", "") + " " + i.get("summary", "")).lower()
           for i in items if i.get("kind") == "filing" for w in EVENT_WORDS):
        points -= 3
        notes.append("RESULTS / BOARD MEETING filing: check before trading")
    elif items:
        notes.append(f"{len(items)} news items")
    return points, "; ".join(notes)


def levels(side, level, candles, budget):
    """Planned entry at the level, stop 1.5 x the 15m ATR away, targets at 1R and 2R."""
    x = to_ist(candles).dropna(subset=["High", "Low", "Close"])
    risk = 1.5 * float(atr(x, 14).iloc[-1])
    way = 1 if side == "BUY" else -1
    entry = round_tick(level)
    stop = round_tick(entry - way * risk)
    qty = int(min(budget["max_loss_per_trade_inr"] / abs(entry - stop), budget["max_order_inr"] / entry))
    return {"Entry": entry, "SL": stop, "Target 1": round_tick(entry + way * risk),
            "Target 2": round_tick(entry + 2 * way * risk), "Qty": qty}


def official(session, symbols):
    """(volume ratio, delivery % and its usual level) by symbol, and the market line, from NSE."""
    bhavcopy.update(datetime.date.fromisoformat(session))
    data = bhavcopy.history(symbols)
    stats = {}
    for symbol, g in data.groupby("SYMBOL"):
        if len(g) > 15:
            past = g.iloc[-21:-1]
            stats[symbol] = {"Vol x": round(float(g.TTL_TRD_QNTY.iloc[-1] / past.TTL_TRD_QNTY.median()), 1),
                             "Deliv %": float(g.DELIV_PER.iloc[-1]), "usual": float(past.DELIV_PER.median())}
    try:
        m = json.loads(bhavcopy.mcp_call("get_market_mood", date=data.DATE.max()))
        nifty, breadth, vix = m["benchmarks"]["Nifty 50"], m["stock_breadth"], m["india_vix"]
        market = (f"Market {m['date']}: Nifty 50 {nifty['change_pct']:+}%, {breadth['up']} shares up / "
                  f"{breadth['down']} down ({breadth['reading']}), India VIX {vix['level']}")
    except (OSError, ValueError, KeyError):
        market = ""
    return stats, market


def build(session):
    folder = HERE / session
    watch = pd.read_csv(folder / "petalix_watchlist.csv")
    watch = watch[watch["Turnover Rs cr"] >= MIN_TURNOVER_CR]
    both_path = folder / "both_agree.csv"
    agreed = set(pd.read_csv(both_path)["Symbol"]) if both_path.exists() else set()
    watch = watch.assign(agreed=watch.Symbol.isin(agreed))
    if watch.empty:
        return watch.drop(columns="agreed"), []
    picks = pd.concat([g.sort_values(["agreed", "Turnover Rs cr"], ascending=False).head(CANDIDATES)
                       for _, g in watch.groupby("Side")])

    # Last day's traded shares against the 20 days before it.
    daily = pd.read_pickle(HERE / "cache" / "daily.pkl")    # written by make_reports.py
    ratios = []
    for symbol in picks.Symbol:
        v = daily[symbol + ".NS"]["Volume"].dropna()
        ratios.append(round(float(v.iloc[-1] / v.iloc[-21:-1].median()), 1) if len(v) > 21 else 0.0)
    picks = picks.assign(**{"Vol x": ratios})

    try:
        stats, market = official(session, picks.Symbol.tolist())
    except (OSError, ValueError):
        stats, market = {}, ""
    picks = picks.assign(**{
        "Vol x": [stats.get(s, {}).get("Vol x", v) for s, v in zip(picks.Symbol, ratios)],
        "Deliv %": [stats.get(s, {}).get("Deliv %") for s in picks.Symbol]})

    news, profit, net, missing = gather(picks.Symbol.tolist())
    if not stats:
        missing.append("NSE bhavcopy (volume is from Yahoo)")
    (HERE / session / "market.txt").write_text(market, encoding="utf-8")
    scored = [score(r, r["agreed"], news, profit, net) for r in picks.to_dict("records")]
    for i, symbol in enumerate(picks.Symbol):
        now_pct, usual = stats.get(symbol, {}).get("Deliv %"), stats.get(symbol, {}).get("usual")
        # Real buying or selling behind the move: delivery well above its own usual level.
        if now_pct and usual and now_pct >= 1.2 * usual:
            scored[i] = (scored[i][0] + 1, f"{scored[i][1]}; delivery {now_pct:.0f}% (usual {usual:.0f}%)")
    for i, symbol in enumerate(picks.Symbol):
        # An ex-date today (dividend, split, bonus) moves the price, so the levels no longer fit.
        try:
            actions = json.loads(bhavcopy.mcp_call("get_corporate_actions", symbol=symbol,
                                                   fromDate=session, toDate=session))["actions"]
        except (OSError, ValueError, KeyError):
            missing.append("some ex-dates")
            continue
        if actions:
            scored[i] = (scored[i][0] - 3, f"{scored[i][1]}; EX-DATE TODAY ({actions[0]['purpose']}): levels unreliable")
    missing = list(dict.fromkeys(missing))
    picks = picks.assign(Score=[s[0] for s in scored], Why=[s[1] for s in scored])
    picks = picks.sort_values(["Score", "Turnover Rs cr"], ascending=False)
    picks = pd.concat([picks[picks.Side == "BUY"].head(KEEP_BUY), picks[picks.Side == "SELL"].head(KEEP_SELL)])
    m15 = pd.read_pickle(HERE / "cache" / "m15.pkl")        # written by make_reports.py
    budget = json.loads((SKILL / "trader-budget" / "config.example.json").read_text(encoding="utf-8"))
    plan = pd.DataFrame([levels(r["Side"], r["Break level"], m15[r["Symbol"] + ".NS"], budget)
                         for r in picks.to_dict("records")], index=picks.index)
    picks = picks.drop(columns=["agreed", "Stop", "Target"], errors="ignore").join(plan)
    return picks, missing


def write(session, picks, missing):
    folder = HERE / session
    picks.to_csv(folder / "shortlist.csv", index=False)
    head = "".join(f"<th>{html.escape(c)}</th>" for c in picks.columns)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in row) + "</tr>"
                   for row in picks.itertuples(index=False))
    note = f"<p>Missing today: {html.escape(', '.join(missing))}.</p>" if missing else ""
    (folder / "shortlist.html").write_text(
        "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
        f"<title>Shortlist {session}</title><style>body{{font-family:Arial;margin:20px}}"
        "table{border-collapse:collapse;font-size:13px}td,th{border:1px solid #ddd;padding:6px;text-align:left}"
        f"</style><h1>Shortlist for {session}</h1>{note}<table><tr>{head}</tr>{body}</table>"
        "<p>Paper trading only. The score is a checklist and has not been backtested.</p>", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    a = ap.parse_args()
    picks, missing = build(a.session)
    write(a.session, picks, missing)
    print(picks.to_string(index=False) if not picks.empty else "No share passes.")
    if missing:
        print("Missing:", ", ".join(missing))


if __name__ == "__main__":
    main()

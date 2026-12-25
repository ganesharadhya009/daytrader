"""Market-hours entry alerts for the morning shortlist, and a paper-trade log.

    python reports/live_alerts.py                         # 09:25 task: watch until 15:00
    python reports/live_alerts.py --replay 2026-12-24 --session 2026-12-28   # dry run, sends nothing

An alert needs a completed 15-minute candle to close past the morning's level on
at least 1.5 times the average candle volume. It places no orders.
"""
import argparse
import datetime
import json
import re
import shutil
import sys
import time

import pandas as pd

import bhavcopy
import daily_telegram as tg
import sectors
import shortlist
from shortlist import HERE, PAPER, SKILL, nse

sys.path.insert(0, str(HERE.parent / "petalix_nse_mtf_scanner"))
from petalix_scanner.data_provider import download_batch  # noqa: E402
from petalix_scanner.indicators import atr  # noqa: E402
from petalix_scanner.market import round_tick, to_ist  # noqa: E402

VOLUME_X = 1.5
RESULTS = HERE / "paper_results.csv"


def ist_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + nse.IST


def find_entry(candles, row, day, now):
    """The first completed candle of `day` that closes past the level with volume, or None.
    A share whose day opens beyond the level is skipped: the breakout already happened."""
    x = to_ist(candles).dropna(subset=["High", "Low", "Close"])
    x = x[x.index + pd.Timedelta(minutes=15) <= now]
    avg = x["Volume"].rolling(20).mean().shift(1)
    today = x[x.index.date == day]
    if today.empty:
        return None
    side = 1 if row["Side"] == "BUY" else -1
    level = float(row["Break level"])
    if side * (float(today["Open"].iloc[0]) - level) > 0:
        return None
    for start, bar in today.iterrows():
        if start.strftime("%H:%M") >= "15:00":
            break
        volume = bar["Volume"] / avg.loc[start] if avg.loc[start] > 0 else 0
        if side * (bar["Close"] - level) > 0 and volume >= VOLUME_X:
            risk = 1.5 * float(atr(x.loc[:start], 14).iloc[-1])
            entry = round_tick(float(bar["Close"]))
            return {"symbol": row["Symbol"], "side": row["Side"], "entry": entry,
                    "stop": round_tick(entry - side * risk), "target": round_tick(entry + side * risk),
                    "target2": round_tick(entry + 2 * side * risk),
                    "volume_x": round(float(volume), 1), "start": start,
                    "time": (start + pd.Timedelta(minutes=15)).strftime("%H:%M")}
    return None


def pipeline(hit, day):
    """exit -> timemachine -> budget -> risk for a long. The skill plans longs only."""
    if hit["side"] != "BUY":
        return "Short: the skill's plan, odds and risk checks cover longs only."
    config = PAPER / "trader" / "config.json"
    if not config.exists():
        config.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(SKILL / "trader-budget" / "config.example.json", config)
    for old in ("plan.json", "orders.json"):
        (config.parent / old).unlink(missing_ok=True)
    skill = shortlist.skill
    skill("trader-exit/exit.py", "plan", "--symbol", hit["symbol"], "--entry", str(hit["entry"]),
          "--setup", "level", "--stop", f"price:{hit['stop']}", "--target", f"price:{hit['target']}",
          "--date", day.isoformat(), "--time", hit["time"], "--write")
    odds = skill("trader-timemachine/timemachine.py", "run")
    size = skill("trader-budget/size.py", "--write")
    risk = skill("trader-risk/check.py", "--no-write")
    lines = []
    first = re.search(r"target first\s+([\d.]+) %", odds)
    stopped = re.search(r"stop first\s+([\d.]+) %", odds)
    if first and stopped:
        lines.append(f"Replay odds: target first {first[1]}%, stop first {stopped[1]}%")
    for text, start in ((size, "Size:"), (risk, "PASS"), (risk, "BLOCK")):
        lines += [ln.strip() for ln in text.splitlines() if ln.startswith(start)][:1]
    return "\n".join(lines) or "Plan checks did not run; size it yourself."


def nifty(side):
    """Nifty 50 right now from NSE's cm-market server, flagged when the trade goes against it."""
    try:
        q = json.loads(bhavcopy.mcp_call("cm_get_index_quote", url=bhavcopy.LIVE, indexName="NIFTY 50"))["index"]
        change = float(q["percChange"])
    except (OSError, ValueError, KeyError):
        return "Nifty 50: not available"
    against = (change < -0.3 and side == "BUY") or (change > 0.3 and side == "SELL")
    return f"Nifty 50 now {change:+.2f}%" + (" - AGAINST the market" if against else "")


def settle(hit, candles, day):
    """How the paper trade ended: stop (counted first), target, or the 15:00 price."""
    x = to_ist(candles).dropna(subset=["High", "Low", "Close"])
    after = x[(x.index > hit["start"]) & (x.index.date == day)]
    after = after[after.index.strftime("%H:%M") < "15:00"]
    side = 1 if hit["side"] == "BUY" else -1
    exit_price, how = hit["entry"], "time"
    for _, bar in after.iterrows():
        if side * (bar["Open"] - hit["stop"]) <= 0:
            exit_price, how = float(bar["Open"]), "stop"
            break
        if (bar["Low"] <= hit["stop"]) if side == 1 else (bar["High"] >= hit["stop"]):
            exit_price, how = hit["stop"], "stop"
            break
        if (bar["High"] >= hit["target"]) if side == 1 else (bar["Low"] <= hit["target"]):
            exit_price, how = hit["target"], "target"
            break
        exit_price = float(bar["Close"])
    r = side * (exit_price - hit["entry"]) / abs(hit["entry"] - hit["stop"])
    return {"date": day.isoformat(), "symbol": hit["symbol"], "side": hit["side"], "time": hit["time"],
            "entry": hit["entry"], "stop": hit["stop"], "target": hit["target"],
            "exit": round(exit_price, 2), "how": how, "result_R": round(r, 2)}


def fetch(symbols):
    try:
        return download_batch([nse.yahoo(s) for s in symbols], "15m", "5d")
    except Exception as exc:
        print("download failed:", type(exc).__name__, flush=True)
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", help="YYYY-MM-DD: run that day's candles at once and send nothing")
    ap.add_argument("--session", help="shortlist folder (default: today)")
    a = ap.parse_args()
    tg.stay_awake()
    day = datetime.date.fromisoformat(a.replay) if a.replay else ist_now().date()
    if day.weekday() >= 5 or day.isoformat() in nse.NSE_HOLIDAYS:
        print(f"{day}: market closed")
        return 0
    path = HERE / (a.session or day.isoformat()) / "shortlist.csv"
    cfg = None if a.replay or not tg.CONFIG.exists() else tg.config()

    def say(text):
        print(text + "\n", flush=True)
        if cfg:
            try:
                tg.send(cfg, text)
            except RuntimeError as exc:
                print(exc, flush=True)

    if not path.exists():
        say(f"No shortlist for {day}: the morning scan did not finish. No entry alerts today.")
        return 1
    rows = pd.read_csv(path).to_dict("records")
    hits = {}
    of = sectors.industry()
    market, groups = sectors.momentum(of)
    while True:
        now = pd.Timestamp(f"{day} 15:00" if a.replay else ist_now(), tz="Asia/Kolkata")
        data = fetch([r["Symbol"] for r in rows])
        for row in rows:
            frame = data.get(nse.yahoo(row["Symbol"]))
            if row["Symbol"] in hits or frame is None:
                continue
            hit = find_entry(frame, row, day, now)
            if not hit:
                continue
            hits[row["Symbol"]] = hit
            age = (now - hit["start"]).total_seconds() / 60 - 15
            late = "" if a.replay or age <= 20 else f"\nLATE: this closed {age:.0f} minutes ago."
            say(f"{hit['side']} {hit['symbol']} at {hit['time']}: closed past {row['Break level']} on "
                f"{hit['volume_x']}x volume\nentry {hit['entry']} | stop {hit['stop']} | target 1 {hit['target']} | target 2 {hit['target2']}\n"
                f"{'' if a.replay else nifty(hit['side']) + chr(10)}"
                f"{sectors.note(hit['symbol'], hit['side'], of, market, groups)}\n"
                f"{pipeline(hit, day)}\nWhy listed: {row['Why']}{late}")
        if a.replay or now.strftime("%H:%M") >= "15:00":
            break
        # Wake one minute after the next 15-minute candle closes.
        current = ist_now()
        nxt = current.replace(second=0, microsecond=0) + datetime.timedelta(minutes=15 - current.minute % 15 + 1)
        time.sleep(max(60, (nxt - current).total_seconds()))

    data = fetch(list(hits)) if hits else {}
    done = [settle(h, data[nse.yahoo(s)], day) for s, h in hits.items() if nse.yahoo(s) in data]
    if not done:
        say(f"{day}: no shortlisted share triggered." if not hits else f"{day}: could not price the results.")
        return 0
    table = pd.DataFrame(done)
    total = table
    if not a.replay:
        table.to_csv(RESULTS, mode="a", header=not RESULTS.exists(), index=False)
        total = pd.read_csv(RESULTS)
    lines = [f"Paper results {day} (before charges):"]
    lines += [f"{r['symbol']} {r['side']}: {r['how']} {r['result_R']:+.2f}R" for r in done]
    lines.append(f"Today {table.result_R.sum():+.2f}R. All time: {len(total)} trades, "
                 f"{total.result_R.sum():+.2f}R, {100 * (total.result_R > 0).mean():.0f}% winners.")
    say("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

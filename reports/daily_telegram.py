"""Morning job: run the full NSE report and send the shortlist to Telegram.

    python reports/daily_telegram.py --chat-id     # after messaging your bot once: shows your chat id
    python reports/daily_telegram.py --test        # send a test message
    python reports/daily_telegram.py               # the daily run (what the 6 AM task does)
    python reports/daily_telegram.py --send-only   # resend today's shortlist without rescanning
    python reports/daily_telegram.py --send-only --date 2026-12-28

The bot token stays on this PC in reports/telegram.json: {"bot_token": "...", "chat_id": "..."}.
It does nothing on NSE holidays and weekends. It places no orders.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "day-trader-skill-nse" / "trader-common"))
import nse  # noqa: E402
import sectors  # noqa: E402

CONFIG = HERE / "telegram.json"


def config():
    if not CONFIG.exists():
        sys.exit(f"Create {CONFIG} first (see telegram.example.json).")
    return json.loads(CONFIG.read_text(encoding="utf-8-sig"))


def api(method, cfg, files=None, **data):
    """Call the Bot API. Errors are reported without the URL, which contains the token."""
    last = "no answer"
    for attempt in range(3):
        try:
            if files:
                for _, handle, _ in files.values():
                    handle.seek(0)
            r = requests.post(f"https://api.telegram.org/bot{cfg['bot_token']}/{method}",
                              data=data, files=files, timeout=60)
            body = r.json()
            if body.get("ok"):
                return body["result"]
            last = body.get("description", f"HTTP {r.status_code}")
        except (requests.RequestException, ValueError) as exc:
            last = type(exc).__name__
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Telegram {method} failed: {last}")


def send(cfg, text):
    api("sendMessage", cfg, chat_id=cfg["chat_id"], text=text[:4000])


def read(path):
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def message(folder, day):
    picks = read(folder / "shortlist.csv")
    lines = [f"NSE paper-trade list for {day:%a %d %b %Y}"]
    mood = folder / "market.txt"
    if mood.exists() and mood.read_text(encoding="utf-8"):
        lines.append(mood.read_text(encoding="utf-8"))
    if picks.empty:
        return lines[0] + "\nNo shares pass the filters today."
    of = sectors.industry()
    market, groups = sectors.momentum(of)
    if market:
        lines.append(f"Market momentum: {market['Trend']} (5 days {market['5 days %']:+}%, {market['Above 20 EMA %']}% above 20 EMA). "
                     "Skip any share marked AVOID.")
    for side, title in (("BUY", "BUY above the level"), ("SELL", "SELL (intraday) below the level")):
        lines += ["", title]
        rows = picks[picks.Side == side].to_dict("records")
        for r in rows:
            lines.append(f"{r['Symbol']} [{r['Score']}] (last {r['Close']})\n"
                         f"   Entry {r['Entry']} | SL {r['SL']} | T1 {r['Target 1']} | T2 {r['Target 2']} | "
                         f"qty {r['Qty']}\n   {r['Why']}\n   "
                         f"{sectors.note(r['Symbol'], side, of, market, groups)}")
        if not rows:
            lines.append("none")
    lines += ["", "HOW TO ENTER (15-minute chart)",
              "1. Skip the share if it opens already past Entry.",
              "2. Wait for a 15m candle to CLOSE above Entry (BUY) or below it (SELL). A touch or wick is not enough.",
              "3. That candle's volume must be 1.5x the average of the previous 20 candles.",
              "4. Enter just after the close and set the SL at once. Use the alert's SL and T1.",
              "5. One trade per share a day. No entry after 15:00; exit everything by 15:00.",
              "No alert = no trade. Qty risks about Rs 1,000. Paper trading only."]
    return "\n".join(lines)


def stay_awake():
    """A timer wake lets Windows sleep again after about 2 minutes; hold it until this process ends."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # continuous, system required


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--chat-id", action="store_true")
    ap.add_argument("--send-only", action="store_true")
    ap.add_argument("--date", help="YYYY-MM-DD (default: today in India)")
    a = ap.parse_args()
    stay_awake()
    if a.chat_id:
        chats = {u["message"]["chat"]["id"] for u in api("getUpdates", config()) if "message" in u}
        print("chat ids:", ", ".join(map(str, chats)) or "none yet: send your bot a message first")
        return 0
    if a.test:
        send(config(), "Test from your NSE scanner. The daily list will arrive here.")
        print("sent")
        return 0

    today = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + nse.IST
    day = datetime.date.fromisoformat(a.date) if a.date else today.date()
    if day.weekday() >= 5 or day.isoformat() in nse.NSE_HOLIDAYS:
        print(f"{day}: market closed, nothing to do")
        return 0
    cfg = config() if CONFIG.exists() else None
    folder = HERE / day.isoformat()
    if not a.send_only:
        run = subprocess.run([sys.executable, str(HERE / "make_reports.py"), "--session", day.isoformat()],
                             env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8"))
        if run.returncode:
            if cfg:
                send(cfg, f"NSE scan for {day} FAILED. See reports/daily.log on your PC.")
            return run.returncode
    if not a.send_only:
        short = subprocess.run([sys.executable, str(HERE / "shortlist.py"), "--session", day.isoformat()],
                               env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8"))
        if short.returncode:
            if cfg:
                send(cfg, f"NSE shortlist for {day} FAILED. See reports/daily.log on your PC.")
            return short.returncode
    if subprocess.run([sys.executable, str(HERE / "dashboard.py"), "--session", day.isoformat()]).returncode:
        print("dashboard failed; sending the list without it")
    text = message(folder, day)
    print(text)
    if not cfg:
        print(f"Not sent: {CONFIG} is missing.")
        return 1
    send(cfg, text)
    for name in ("dashboard.html",):
        report = folder / name
        if report.exists():
            with report.open("rb") as fh:
                api("sendDocument", cfg, files={"document": (f"nse_{day}_{name}", fh, "text/html")},
                    chat_id=cfg["chat_id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())

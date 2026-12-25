"""NSE's own daily data: a local folder of bhavcopy CSVs, plus the NSE MCP market mood.

    python reports/bhavcopy.py            # fetch the days that are missing

One file a trading day in data/bhavcopy/, every symbol, with delivery quantity.
"""
import datetime
import json
import time
from pathlib import Path

import pandas as pd
import requests

FOLDER = Path(__file__).resolve().parent.parent / "data" / "bhavcopy"
URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{:%d%m%Y}.csv"
MCP = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
LIVE = "https://mcp.nseindia.in/cmmkt/mcp"      # cm-market: live quotes and indices
AGENT = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}   # NSE stalls other agents
DAYS = 400


def update(before):
    """Download the days before `before` that are not on disk. Returns how many were added."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    added = failed = 0
    for back in range(1, DAYS + 1):
        day = before - datetime.timedelta(days=back)
        path, closed = FOLDER / f"{day}.csv", FOLDER / f"{day}.none"
        if day.weekday() >= 5 or path.exists() or closed.exists():
            continue
        try:
            reply = requests.get(URL.format(day), headers=AGENT, timeout=30)
        except requests.RequestException:
            failed += 1
            if failed >= 3:
                raise OSError("NSE archive is not answering")
            continue
        ok = reply.status_code == 200 and reply.text.startswith("SYMBOL")
        # On a holiday the archive can repeat the previous day's file: keep only the right date.
        if ok and f"{day:%d-%b-%Y}" not in reply.text[:600]:
            closed.touch()
        elif ok:
            path.write_bytes(reply.content)
            added += 1
        elif reply.status_code == 404 and back > 5:
            closed.touch()               # a holiday: do not ask again
        time.sleep(0.3)
    return added


def history(symbols, days=25):
    """The last `days` sessions of the given shares, oldest first."""
    frames = []
    for path in sorted(FOLDER.glob("*.csv"))[-days:]:
        x = pd.read_csv(path, skipinitialspace=True)
        x = x[x.SYMBOL.isin(symbols) & x.SERIES.isin(["EQ"])].assign(DATE=path.stem)
        frames.append(x)
    out = pd.concat(frames)
    out["DELIV_PER"] = pd.to_numeric(out["DELIV_PER"], errors="coerce")
    return out


def mcp_call(tool, url=MCP, **arguments):
    """One tool call on an NSE MCP server (no login)."""
    session = requests.Session()
    session.headers.update(AGENT | {"Content-Type": "application/json",
                                    "Accept": "application/json, text/event-stream"})

    def post(body):
        reply = session.post(url, json={"jsonrpc": "2.0", **body}, timeout=40)
        reply.raise_for_status()
        if reply.headers.get("Mcp-Session-Id"):
            session.headers["Mcp-Session-Id"] = reply.headers["Mcp-Session-Id"]
        text = reply.text
        if not text.strip():
            return {}
        return json.loads(text if text.startswith("{") else text.split("data:", 1)[1].split("\n")[0])

    post({"id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "client", "version": "1"}}})
    post({"method": "notifications/initialized"})
    result = post({"id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})["result"]
    if result.get("isError"):
        raise OSError(f"NSE MCP {tool} failed")
    return result["content"][0]["text"]


if __name__ == "__main__":
    print("added", update(datetime.date.today()), "files;", len(list(FOLDER.glob("*.csv"))), "on disk")

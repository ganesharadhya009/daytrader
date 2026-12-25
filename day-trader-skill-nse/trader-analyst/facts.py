#!/usr/bin/env python3
"""Earnings facts for trader-analyst (India): quarterly revenue, profit and EPS
with growth, from Yahoo's fundamentals feed. Standard library only.

    python3 facts.py TCS INFY
    python3 facts.py RELIANCE --json
    python3 facts.py TCS --offline DIR        # read DIR/TCS.json

Figures are rupees crore as Yahoo reports them (unofficial, may lag or have
gaps). Confirm anything that matters against the filing on nseindia.com.
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "trader-common"))
import nse  # noqa: E402

UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0)"
# Yahoo files Indian revenue under OperatingRevenue and often has no EPS.
FIELDS = {"quarterlyTotalRevenue": "revenue", "quarterlyOperatingRevenue": "revenue",
          "quarterlyNetIncome": "net_income", "quarterlyDilutedEPS": "eps"}
URL = ("https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/%s"
       "?type=%s&period1=%d&period2=%d")


def parse(doc):
    """Yahoo timeseries JSON -> {"YYYY-MM-DD": {"revenue":, "net_income":, "eps":}}."""
    out = {}
    for series in ((doc or {}).get("timeseries") or {}).get("result") or []:
        key = ((series.get("meta") or {}).get("type") or [""])[0]
        for row in series.get(key) or []:
            if row and key in FIELDS:
                out.setdefault(row["asOfDate"], {})[FIELDS[key]] = float(row["reportedValue"]["raw"])
    return out


def growth(quarters, date, field, days):
    """Percent change from the quarter ending about `days` earlier, or None."""
    then = datetime.date.fromisoformat(date) - datetime.timedelta(days=days)
    for d, q in quarters.items():
        if abs((datetime.date.fromisoformat(d) - then).days) <= 20:
            old, new = q.get(field), quarters[date].get(field)
            if old and new is not None and old > 0:
                return round(100.0 * (new / old - 1), 1)
    return None


def table(quarters):
    rows = []
    for date in sorted(quarters, reverse=True):
        q = quarters[date]
        row = {"quarter_end": date,
               "revenue_cr": round(q["revenue"] / 1e7, 1) if "revenue" in q else None,
               "net_income_cr": round(q["net_income"] / 1e7, 1) if "net_income" in q else None,
               "eps": q.get("eps")}
        for field in ("revenue", "net_income"):
            row[field + "_qoq_pct"] = growth(quarters, date, field, 91)
            row[field + "_yoy_pct"] = growth(quarters, date, field, 365)
        rows.append(row)
    return rows


def load(symbol, offline=None):
    if offline:
        with open(os.path.join(offline, nse.bare(symbol) + ".json"), encoding="utf-8") as fh:
            return json.load(fh)
    now = int(time.time())
    url = URL % (nse.url_symbol(symbol), ",".join(FIELDS), now - 3 * 366 * 86400, now)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Quarterly results for NSE shares.")
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--offline", metavar="DIR")
    a = ap.parse_args(argv)
    out = {}
    for t in a.tickers:
        try:
            out[nse.bare(t)] = table(parse(load(t, a.offline)))
        except (OSError, ValueError, KeyError) as e:
            print("facts.py: %s: %s" % (t, e), file=sys.stderr)
    if a.json:
        print(json.dumps(out, indent=2))
    else:
        for sym, rows in out.items():
            print("%s (Rs crore, Yahoo)" % sym)
            if not rows:
                print("  no quarterly data")
            for r in rows:
                print("  %s  revenue %s (YoY %s%%)  profit %s (YoY %s%%)  EPS %s" % (
                    r["quarter_end"], r["revenue_cr"], r["revenue_yoy_pct"], r["net_income_cr"],
                    r["net_income_yoy_pct"], r["eps"]))
    return 0 if any(out.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

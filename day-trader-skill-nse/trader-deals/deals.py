#!/usr/bin/env python3
"""Deal Tracker for trader-deals: NSE bulk and block deals. Standard library only.

    python3 deals.py                          # the latest day's deals
    python3 deals.py --tickers RELIANCE TCS   # only these symbols
    python3 deals.py --client "GOLDMAN"       # only clients whose name contains this
    python3 deals.py --offline DIR            # read DIR/bulk.csv and DIR/block.csv

A bulk deal is over 0.5 % of a company's shares by one client in a day; a block
deal is one large negotiated trade in the block window. NSE publishes both after
the close, so they are never intraday signals. Exit code 0 when something matched.
"""
import argparse
import csv
import io
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "trader-common"))
import nse  # noqa: E402

URL = "https://nsearchives.nseindia.com/content/equities/%s.csv"
UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0)"


def parse(text, kind):
    """One NSE deals CSV -> rows. NSE writes 'NO RECORDS' on an empty day."""
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        r = {(k or "").strip(): (v or "").strip() for k, v in row.items() if isinstance(v, (str, type(None)))}
        try:
            out.append({"kind": kind, "date": r["Date"], "symbol": r["Symbol"].upper(),
                        "client": r["Client Name"], "side": r["Buy/Sell"].upper(),
                        "qty": int(float(r["Quantity Traded"].replace(",", ""))),
                        "price": float(r["Trade Price / Wght. Avg. Price"].replace(",", ""))})
        except (KeyError, ValueError):
            continue
    return out


def select(rows, tickers=None, client=None):
    want = {nse.bare(t) for t in tickers or []}
    out = [r for r in rows
           if (not want or r["symbol"] in want) and (not client or client.upper() in r["client"].upper())]
    return sorted(out, key=lambda r: -r["qty"] * r["price"])


def load(kind, offline=None):
    if offline:
        with open(os.path.join(offline, kind + ".csv"), encoding="utf-8") as fh:
            return fh.read()
    req = urllib.request.Request(URL % kind, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE bulk and block deals.")
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--client")
    ap.add_argument("--show", type=int, default=25)
    ap.add_argument("--offline", metavar="DIR")
    a = ap.parse_args(argv)
    rows = []
    for kind in ("bulk", "block"):
        try:
            rows += parse(load(kind, a.offline), kind)
        except OSError as e:
            print("deals.py: could not read %s deals: %s" % (kind, e), file=sys.stderr)
    hits = select(rows, a.tickers, a.client)
    if not hits:
        print("No matching bulk or block deals in NSE's latest files.")
        return 1
    print("NSE deals, largest first (%d of %d shown):" % (min(a.show, len(hits)), len(hits)))
    for r in hits[:a.show]:
        print("  %s %-5s %-12s %-4s %11s @ Rs %10.2f  Rs %8.1f cr  %s" % (
            r["date"], r["kind"], r["symbol"], r["side"], "{:,}".format(r["qty"]), r["price"],
            r["qty"] * r["price"] / 1e7, r["client"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

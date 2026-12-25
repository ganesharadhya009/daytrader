"""India (NSE/BSE) market facts shared by every trader-* tool. Standard library only.

Times are IST (UTC+5:30, no daylight saving). Money is rupees. Inside the tools a
share is its bare NSE symbol (RELIANCE); Yahoo wants RELIANCE.NS, and a BSE-only
share is written with its suffix (XYZ.BO) everywhere.
"""
import datetime
import sys
import urllib.parse

# Company names and filings carry characters a Windows console cannot print.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

IST = datetime.timedelta(hours=5, minutes=30)
OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)

# Capital-market holidays from NSE's holiday-master API, fetched 2026-12-25.
NSE_HOLIDAYS = {
    "2026-01-15": "Maharashtra municipal elections",
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Ram Navami",
    "2026-03-31": "Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali Balipratipada",
    "2026-11-24": "Guru Nanak Jayanti",
    "2026-12-25": "Christmas",
}
# NSE has no scheduled half days. The Diwali muhurat session is not traded by these tools.
NSE_SPECIAL_CLOSE = {}
CALENDAR_YEARS = (2026,)

# Zerodha equity intraday (NSE), from zerodha.com/charges read 2026-12-25.
BROKERAGE_PCT, BROKERAGE_CAP = 0.0003, 20.0
STT_SELL = 0.00025
EXCHANGE_TXN = 0.0000307
SEBI_FEE = 10 / 1e7
STAMP_BUY = 0.00003
GST = 0.18


def to_ist(utc):
    return utc.replace(tzinfo=None) + IST


def ist_to_utc(local):
    return local - IST


def ist_offset(utc=None):
    return 5.5


def bare(symbol):
    """RELIANCE.NS -> RELIANCE. A BSE symbol keeps .BO."""
    s = str(symbol).strip().upper()
    if s.startswith("NSE:"):
        s = s[4:]
    return s[:-3] if s.endswith(".NS") else s


def yahoo(symbol):
    """RELIANCE -> RELIANCE.NS. Indices (^NSEI) and .BO symbols pass through."""
    s = bare(symbol)
    return s if s.startswith("^") or s.endswith(".BO") else s + ".NS"


def url_symbol(symbol):
    """For a URL: M&M -> M%26M.NS."""
    return urllib.parse.quote(yahoo(symbol), safe="^.-")


def tick_size(price):
    """NSE cash-market tick by price band (bands revised April 2025)."""
    for limit, tick in ((250, 0.01), (1000, 0.05), (5000, 0.10), (10000, 0.50), (20000, 1.00)):
        if price <= limit:
            return tick
    return 5.00


def round_trip_charges(buy_price, sell_price, qty):
    """Rupees of brokerage, taxes and fees for an intraday buy and sell of qty shares."""
    buy, sell = buy_price * qty, sell_price * qty
    brokerage = sum(min(v * BROKERAGE_PCT, BROKERAGE_CAP) for v in (buy, sell))
    txn = (buy + sell) * EXCHANGE_TXN
    sebi = (buy + sell) * SEBI_FEE
    total = brokerage + txn + sebi + sell * STT_SELL + buy * STAMP_BUY + GST * (brokerage + txn + sebi)
    return round(total, 2)

"""NSE session calendar, session-anchored candles and price ticks."""
from datetime import time

import pandas as pd

TZ = "Asia/Kolkata"
OPEN = time(9, 15)
CLOSE = time(15, 30)
OPEN_MINUTE = 9 * 60 + 15

# Capital-market holidays from NSE's holiday-master API, fetched 2026-12-25.
# NSE publishes each year separately: add later dates in config "extra_holidays".
NSE_HOLIDAYS = {
    "2026-01-15", "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
    "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14", "2026-10-02",
    "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25",
}


def is_trading_day(day, extra=()):
    return day.weekday() < 5 and day.isoformat() not in NSE_HOLIDAYS and day.isoformat() not in set(extra)


def is_market_open(now, extra=()):
    return is_trading_day(now.date(), extra) and OPEN <= now.time() <= CLOSE


def to_ist(df):
    """Index as IST. Yahoo intraday is tz-aware; a naive index is taken as UTC."""
    x = df.copy()
    if x.index.tz is None:
        x.index = x.index.tz_localize("UTC")
    x.index = x.index.tz_convert(TZ)
    return x


def session_candles(df, minutes, now):
    """Completed candles anchored at the 09:15 open, as TradingView draws NSE charts.

    Input rows are stamped with their OPEN time. Output is indexed by open time and has an
    "End" column; the day's last candle ends at 15:30 even when it is shorter.
    240 minutes gives 09:15-13:15 and 13:15-15:30.
    """
    x = to_ist(df)
    minute = x.index.hour * 60 + x.index.minute
    x = x[(minute >= OPEN_MINUTE) & (minute < 15 * 60 + 30)]
    if x.empty:
        return x.assign(End=x.index)
    bucket = (x.index.hour * 60 + x.index.minute - OPEN_MINUTE) // minutes
    day = x.index.normalize()
    start = day + pd.to_timedelta(OPEN_MINUTE + bucket * minutes, unit="m")
    out = x.groupby(start).agg({"Open": "first", "High": "max", "Low": "min",
                                "Close": "last", "Volume": "sum"})
    end = out.index + pd.Timedelta(minutes=minutes)
    close = out.index.normalize() + pd.Timedelta(hours=15, minutes=30)
    out["End"] = end.where(end <= close, close)
    return out[out["End"] <= now].dropna(subset=["Open", "High", "Low", "Close"])


def tick_size(price):
    """NSE cash-market tick by price band (bands revised April 2025)."""
    for limit, tick in ((250, 0.01), (1000, 0.05), (5000, 0.10), (10000, 0.50), (20000, 1.00)):
        if price <= limit:
            return tick
    return 5.00


def round_tick(price):
    tick = tick_size(price)
    return round(round(price / tick) * tick, 2)

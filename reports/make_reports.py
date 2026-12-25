"""Full-NSE run of both scanners, a like-for-like backtest and one HTML report.

    python reports/make_reports.py --session 2026-12-28        # download + report
    python reports/make_reports.py --session 2026-12-28 --reuse   # reuse today's download

--session is the trading day you are preparing for. Candles before it count as complete.
"""
import argparse
import html
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
PETALIX = BASE / "petalix_nse_mtf_scanner"
SKILL = BASE / "day-trader-skill-nse"
sys.path[:0] = [str(PETALIX), str(SKILL / "trader-common")]

import nse  # noqa: E402
from petalix_scanner.data_provider import fetch_all, load_nse_symbols  # noqa: E402
from petalix_scanner.indicators import atr, ema  # noqa: E402
from petalix_scanner.market import round_tick, tick_size, session_candles, to_ist  # noqa: E402
from petalix_scanner.report import write_dashboard  # noqa: E402
from petalix_scanner.strategy import evaluate_symbol, hourly_series  # noqa: E402

SLIPPAGE = 0.0005      # assumed cost per side, on top of brokerage and taxes
POSITION = 40000       # rupees a trade, for charges
TZ = "Asia/Kolkata"


def load_scan():
    spec = importlib.util.spec_from_file_location("scan", SKILL / "trader-scanner" / "scan.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def download(universe, cfg, cache, reuse):
    out = {}
    for name, interval, period in (("daily", "1d", "2y"), ("hourly", "1h", "1y"), ("m15", "15m", "60d")):
        path = cache / f"{name}.pkl"
        if not (reuse and path.exists()):
            data, _ = fetch_all(universe, cfg, interval=interval, period=period)
            print(f"{name}: {len(data)} of {len(universe)}", flush=True)
            # Our own cache file, written and read only by this script.
            pd.to_pickle(data, path)
        out[name] = pd.read_pickle(path)
    return out["daily"], out["hourly"], out["m15"]


def naive_days(daily):
    x = daily[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
    idx = pd.to_datetime(x.index)
    if idx.tz is not None:
        idx = idx.tz_convert(TZ).tz_localize(None)
    x.index = idx.normalize()
    return x


def bias_table(daily, dates):
    """For each session date, the M, W and D bias known before it opened."""
    out = {}
    for name, rule in (("m", "ME"), ("w", "W-FRI"), ("d", None)):
        bars = daily if rule is None else daily.resample(rule).agg(
            {"High": "max", "Low": "min", "Close": "last"}).dropna()
        sign = np.where(bars["Close"] > (bars["High"] + bars["Low"] + bars["Close"]) / 3, 1, -1)
        pos = bars.index.searchsorted(dates) - 1        # last period that ended before the date
        out[name] = np.where(pos >= 0, sign[np.clip(pos, 0, None)], 0)
    return pd.DataFrame(out, index=dates)


def trend_at(candles, times):
    """EMA20 vs EMA50 of the last candle completed by each time: 1, -1 or 0."""
    if len(candles) < 52:
        return np.zeros(len(times))
    sign = np.array(np.sign(ema(candles["Close"], 20) - ema(candles["Close"], 50)))  # writable copy
    sign[:51] = 0
    pos = pd.DatetimeIndex(candles["End"]).searchsorted(times, side="right") - 1
    return np.where(pos >= 0, sign[np.clip(pos, 0, None)], 0)


def outcome(day, i, side, entry, stop, r_mult):
    """Result in R from the candle after i; stop counted first if both are touched."""
    risk = side * (entry - stop)
    target = entry + side * r_mult * risk
    last = entry
    for row in day.iloc[i + 1:].itertuples():
        if row.minute >= 15 * 60:          # flat at 15:00
            break
        if side * (row.Open - stop) <= 0:  # gapped through the stop
            return side * (row.Open - entry) / risk, row.Open
        if (row.Low <= stop) if side == 1 else (row.High >= stop):
            return -1.0, stop
        if (row.High >= target) if side == 1 else (row.Low <= target):
            return float(r_mult), target
        last = row.Close
    return side * (last - entry) / risk, last


def net_r(side, entry, exit_price, risk):
    qty = max(1, int(POSITION // entry))
    buy, sell = (entry, exit_price) if side == 1 else (exit_price, entry)
    cost = nse.round_trip_charges(buy, sell, qty) + SLIPPAGE * (entry + exit_price) * qty
    return (side * (exit_price - entry) * qty - cost) / (risk * qty)


def backtest(symbol, m15, daily, hourly, now):
    """Both entry rules on the same 15m candles. One trade per rule, side and day."""
    x = to_ist(m15).dropna(subset=["Open", "High", "Low", "Close"])
    x = x[x.index + pd.Timedelta(minutes=15) <= now]
    if len(x) < 200:
        return []
    days = naive_days(daily)
    dates = pd.DatetimeIndex(sorted(set(x.index.tz_localize(None).normalize())))
    bias = bias_table(days, dates)
    turnover = (days["Close"] * days["Volume"]).rolling(20).mean().shift(1) / 1e7
    hours = hourly_series(x, hourly, now)
    four = session_candles(hours.drop(columns="End"), 240, now)
    closes = x.index + pd.Timedelta(minutes=15)
    h1, h4 = trend_at(hours, closes), trend_at(four, closes)
    pos = pd.DatetimeIndex(hours["End"]).searchsorted(x.index, side="right") - 1
    x = x.assign(h1=h1, h4=h4, ATR=atr(x, 14), prev=x["Close"].shift(1),
                 lvl_hi=np.where(pos >= 0, hours["High"].to_numpy()[np.clip(pos, 0, None)], np.nan),
                 lvl_lo=np.where(pos >= 0, hours["Low"].to_numpy()[np.clip(pos, 0, None)], np.nan),
                 minute=x.index.hour * 60 + x.index.minute)
    trades = []
    for date, day in x.groupby(x.index.tz_localize(None).normalize()):
        liquid = turnover.reindex([date], method="ffill").iloc[0]
        if not (liquid >= 5) or day["Open"].iloc[0] < 20 or day["minute"].iloc[0] != 9 * 60 + 15:
            continue
        m, w, d = bias.loc[date]
        found = []
        for side, col in ((1, "lvl_hi"), (-1, "lvl_lo")):
            if not (m == w == d == side):
                continue
            hit = np.flatnonzero(((day["h4"] == side) & (day["h1"] == side) & (day["minute"] < 15 * 60)
                                  & (side * (day["Close"] - day[col]) > 0)
                                  & (side * (day["prev"] - day[col]) <= 0)).to_numpy())
            if len(hit):
                i = int(hit[0])
                entry = day["Close"].iloc[i]
                found.append(("Petalix " + ("BUY" if side == 1 else "SELL"), i, side, entry,
                              entry - side * 1.5 * day["ATR"].iloc[i]))
        # Day-trader opening-range breakout: range = first 15m candle, long only, stop at mid.
        top, low = day["High"].iloc[0], day["Low"].iloc[0]
        hit = np.flatnonzero(((day["Close"] > top) & (day["minute"] < 14 * 60 + 45)).to_numpy()[1:])
        if len(hit):
            i = int(hit[0]) + 1
            found.append(("Day-trader ORB", i, 1, day["Close"].iloc[i], (top + low) / 2))
        for rule, i, side, entry, stop in found:
            risk = side * (entry - stop)
            if not risk > entry * 0.0005:
                continue
            for r_mult in (1, 2):
                gross, price = outcome(day, i, side, entry, stop, r_mult)
                trades.append({"rule": rule, "target": f"{r_mult}R", "date": date, "symbol": symbol,
                               "gross": gross, "net": net_r(side, entry, price, risk),
                               "risk_pct": 100 * risk / entry})
    return trades


def summarise(trades):
    rows = []
    for (rule, target), g in trades.groupby(["rule", "target"]):
        by_day = g.groupby("date")["net"].mean()
        rows.append({"Rule": rule, "Target": target, "Trades": len(g), "Days": g["date"].nunique(),
                     "Win %": round(100 * (g["net"] > 0).mean(), 1),
                     "Gross R / trade": round(g["gross"].mean(), 3),
                     "Net R / trade": round(g["net"].mean(), 3),
                     "Winning days %": round(100 * (by_day > 0).mean()),
                     "Median risk %": round(g["risk_pct"].median(), 2)})
    return pd.DataFrame(rows).sort_values("Net R / trade", ascending=False)


def trigger_level(side, level, close):
    """A BUY triggers above the last close and a SELL below it. NSE's official close can already sit
    past the last hour's high or low; then the level moves one tick beyond the close."""
    if side * (level - close) > 0:
        return level
    return round_tick(close + side * tick_size(close))


def watch_row(symbol, daily, hourly, m15, now):
    """Where a share stands before the session: all five frames, and the level to break."""
    days = naive_days(daily)
    if len(days) < 80:
        return None
    turnover = float((days["Close"] * days["Volume"]).tail(20).mean()) / 1e7
    close = float(days["Close"].iloc[-1])
    if turnover < 5 or close < 20:
        return None
    today = pd.DatetimeIndex([pd.Timestamp(now.date())])
    m, w, d = bias_table(days, today).iloc[0]
    hours = hourly_series(to_ist(m15), hourly, now)
    four = session_candles(hours.drop(columns="End"), 240, now)
    h1, h4 = trend_at(hours, [now])[0], trend_at(four, [now])[0]
    if not (m == w == d == h4 == h1) or m == 0:
        return None
    side = int(m)
    level = trigger_level(side, float(hours["High" if side == 1 else "Low"].iloc[-1]), close)
    # Stop 1.5 x the 15m ATR from the level, target the same distance the other way (1R).
    risk = 1.5 * float(atr(to_ist(m15).dropna(subset=["High", "Low", "Close"]), 14).iloc[-1])
    return {"Symbol": symbol, "Side": "BUY" if side == 1 else "SELL", "Close": round(close, 2),
            "Break level": round(level, 2), "Stop": round_tick(level - side * risk),
            "Target": round_tick(level + side * risk), "Away %": round(100 * side * (level / close - 1), 2),
            "Turnover Rs cr": round(turnover, 1),
            "ATR % (daily)": round(100 * float(atr(days, 14).iloc[-1]) / close, 1)}


def table(df):
    if df.empty:
        return "<p>None.</p>"
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = "".join("<tr>" + "".join(
        f"<td>{'' if pd.isna(v) else html.escape(str(v))}</td>" for v in row) + "</tr>"
        for row in df.itertuples(index=False))
    return f'<div class="wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>NSE plan for __SESSION__</title>
<style>body{font-family:Arial,sans-serif;margin:24px;background:#f4f6fa;color:#172033}
.wrap{overflow:auto;max-height:520px;background:#fff;border:1px solid #dde2ea;border-radius:8px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:7px 10px;border-bottom:1px solid #edf0f4;text-align:left;white-space:nowrap}
th{position:sticky;top:0;background:#f8fafc;cursor:pointer}p.note{max-width:900px;line-height:1.5}
input{padding:9px;width:260px;border:1px solid #cfd6e0;border-radius:8px}</style></head><body>
<h1>NSE plan for __SESSION__</h1><p class="note">__INTRO__</p>
<input placeholder="Filter all tables by symbol" oninput="for(const r of document.querySelectorAll('tbody tr'))r.hidden=!r.textContent.toUpperCase().includes(this.value.toUpperCase())">
__BODY__
<p class="note">Free Yahoo data, unofficial and sometimes missing candles. Not investment advice. Nothing was bought or sold.</p>
<script>for(const th of document.querySelectorAll('th'))th.onclick=()=>{const b=th.closest('table').tBodies[0],i=th.cellIndex,d=th.d=!th.d;
[...b.rows].sort((a,c)=>(d?1:-1)*a.cells[i].textContent.localeCompare(c.cells[i].textContent,undefined,{numeric:true})).forEach(r=>b.appendChild(r))}</script>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--cache", default=str(BASE / "reports" / "cache"))
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    cfg = json.loads((PETALIX / "config.json").read_text())
    now = pd.Timestamp(f"{a.session} 09:00", tz=TZ)
    out = BASE / "reports" / a.session
    cache = Path(a.cache)
    out.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)

    universe = load_nse_symbols(cfg["nse_equity_csv"], ["EQ"])
    if a.limit:
        universe = universe.head(a.limit)
    print(f"Universe: {len(universe)} EQ shares", flush=True)
    daily, hourly, m15 = download(universe, cfg, cache, a.reuse)

    scanned, watch, trades, errors = [], [], [], []
    for n, row in enumerate(universe.itertuples(), 1):
        t = row.ticker
        if t not in daily or t not in m15:
            errors.append(row.symbol)
            continue
        try:
            scanned.append(evaluate_symbol(row.symbol, t, m15[t], daily[t], cfg, now, history=hourly.get(t)))
            w = watch_row(row.symbol, daily[t], hourly.get(t), m15[t], now)
            if w:
                watch.append(w)
            trades += backtest(row.symbol, m15[t], daily[t], hourly.get(t), now)
        except Exception as exc:
            errors.append(f"{row.symbol}: {exc}")
        if n % 250 == 0:
            print(f"  analysed {n}", flush=True)

    scan_df = pd.DataFrame(scanned)
    scan_df.to_csv(out / "petalix_full.csv", index=False)
    write_dashboard(scan_df, out / "petalix_dashboard.html", now, len(universe), len(errors))
    (out / "errors.txt").write_text("\n".join(errors), encoding="utf-8")

    # Day-trader skill: its own daily scanner over the same universe.
    scan = load_scan()
    symbols = universe.symbol.tolist()
    data, _ = scan.fetch_spark(symbols, "3mo", "1d", scan.PAUSE)
    hits, counts, last_date = scan.scan_daily(data, symbols, scan.parse_now(f"{a.session} 09:00"), 20.0, 100000)
    dt = pd.DataFrame([{"Symbol": h["symbol"], "Setups": ", ".join(scan.LABEL[s] for s in h["setups"]),
                        "Close": h["price"], "RSI": h["rsi"],
                        "Turnover Rs cr": round(h["price"] * (h["volume"] or 0) / 1e7, 1)} for h in hits])
    dt.to_csv(out / "daytrader_daily.csv", index=False)

    watch_df = pd.DataFrame(watch)
    both = pd.DataFrame()
    buys = sells = watch_df
    if not watch_df.empty:
        watch_df = watch_df.sort_values(["Side", "Turnover Rs cr"], ascending=[True, False])
        watch_df.to_csv(out / "petalix_watchlist.csv", index=False)
        buys = watch_df[watch_df.Side == "BUY"]
        sells = watch_df[watch_df.Side == "SELL"]
        if not dt.empty:
            # Only long setups the two agree on: an oversold share is not a momentum buy.
            momentum = dt[dt["Setups"].str.contains("breakout|flag|reclaimed")]
            both = buys.merge(momentum[["Symbol", "Setups", "RSI"]], on="Symbol")
            both.to_csv(out / "both_agree.csv", index=False)

    trades_df = pd.DataFrame(trades)
    summary = summarise(trades_df) if not trades_df.empty else pd.DataFrame()
    trades_df.to_csv(out / "backtest_trades.csv", index=False)
    summary.to_csv(out / "backtest_summary.csv", index=False)

    body = ("<h2>1. Which rule did better (same shares, same candles)</h2>" + table(summary)
            + f"<p class='note'>R is the amount risked. Net includes Zerodha charges on Rs {POSITION:,} and "
              f"{SLIPPAGE:.2%} slippage a side. Exit at stop, target or 15:00. About 60 days only, one market "
              "period. The opening-range rule is tested on 15-minute candles; the skill itself uses 5-minute.</p>"
            + f"<h2>2. Both agree: long ({len(both)})</h2>" + table(both)
            + f"<h2>3. Petalix watchlist: BUY side, all 5 frames up ({len(buys)})</h2>" + table(buys)
            + f"<h2>4. Petalix watchlist: SELL side, intraday only ({len(sells)})</h2>" + table(sells)
            + f"<h2>5. Day-trader daily setups ({len(dt)})</h2>" + table(dt))
    intro = (f"Data through {last_date}. {len(universe)} NSE EQ shares; {len(errors)} had no usable data in "
             f"Petalix and {len(universe) - counts['fetched']} in the day-trader scan. Watchlists need a traded "
             "value of Rs 5 crore a day and a price of Rs 20 or more. These are levels to watch, not orders: "
             "act only on a completed 15-minute close through the level.")
    (out / "index.html").write_text(PAGE.replace("__SESSION__", a.session).replace("__INTRO__", intro)
                                    .replace("__BODY__", body), encoding="utf-8")
    print(summary.to_string(index=False))
    print(f"watch buy={len(buys)} sell={len(sells)} both={len(both)} daytrader={len(dt)} errors={len(errors)}")
    print(f"Report: {out / 'index.html'}")


if __name__ == "__main__":
    main()

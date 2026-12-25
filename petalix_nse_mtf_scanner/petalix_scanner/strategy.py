import pandas as pd

from .indicators import add_indicators
from .market import TZ, is_market_open, round_tick, session_candles, to_ist


def _unavailable(symbol, ticker, reason):
    return {"symbol": symbol, "ticker": ticker, "signal": "DATA UNAVAILABLE", "reason": reason}


def _period_state(daily, rule, now):
    """Bias of the last COMPLETED day / week / month: close against that period's pivot."""
    x = daily[["High", "Low", "Close"]].copy()
    idx = pd.to_datetime(x.index)
    if idx.tz is not None:
        idx = idx.tz_convert(TZ).tz_localize(None)
    x.index = idx.normalize()
    if rule != "D":
        x = x.resample(rule).agg({"High": "max", "Low": "min", "Close": "last"}).dropna()
    completed = x[x.index < pd.Timestamp(now.date())]
    if completed.empty:
        return None
    last = completed.iloc[-1]
    pivot = (last["High"] + last["Low"] + last["Close"]) / 3
    return {"bias": "BULLISH" if float(last["Close"]) > pivot else "BEARISH", "pivot": float(pivot)}


def _trend(candles, cfg):
    """EMA fast/slow direction of the last completed candle; None until the slow EMA is warm."""
    if len(candles) < cfg["ema_slow"] + 2:
        return None
    last = add_indicators(candles, cfg).iloc[-1]
    if last["EMA20"] > last["EMA50"]:
        return "BULLISH"
    return "BEARISH" if last["EMA20"] < last["EMA50"] else "NEUTRAL"


def hourly_series(intraday, history, now):
    """Completed hourly candles: long 1h history, with the days the 15m data covers
    rebuilt from 15m so the newest candles are current."""
    recent = session_candles(intraday, 60, now)
    if history is None or history.empty:
        return recent
    older = session_candles(history, 60, now)
    if not recent.empty:
        older = older[older.index < recent.index[0].normalize()]
    return pd.concat([older, recent]).sort_index()


def _turnover_crore(daily):
    tail = daily.tail(20)
    return float((tail["Close"] * tail["Volume"]).mean()) / 1e7


def evaluate_symbol(symbol, ticker, intraday, daily, cfg, now, history=None):
    if intraday is None or len(intraday) < cfg["minimum_intraday_bars"]:
        return _unavailable(symbol, ticker, "Insufficient 15-minute history")
    if daily is None or len(daily) < cfg["minimum_daily_bars"]:
        return _unavailable(symbol, ticker, "Insufficient daily history for M/W/D levels")

    x = to_ist(intraday)
    # A 15m candle timestamp is its opening time; use it only after its close.
    x = x[x.index + pd.Timedelta(minutes=15) <= now]
    if len(x) < cfg["minimum_intraday_bars"]:
        return _unavailable(symbol, ticker, "No sufficient completed 15-minute candles")
    x = add_indicators(x, cfg).dropna(subset=["EMA20", "EMA50", "RSI", "ADX", "ATR"])
    if len(x) < 3:
        return _unavailable(symbol, ticker, "Indicator warm-up incomplete")
    last, prior = x.iloc[-1], x.iloc[-2]
    candle_open = x.index[-1]

    d = _period_state(daily, "D", now)
    w = _period_state(daily, "W-FRI", now)
    m = _period_state(daily, "ME", now)
    if not all([m, w, d]):
        return _unavailable(symbol, ticker, "Completed monthly/weekly/daily history unavailable")

    hourly = hourly_series(intraday, history, now)
    h1 = _trend(hourly, cfg)
    if h1 is None:
        return _unavailable(symbol, ticker, "Hourly history insufficient")
    h4 = _trend(session_candles(hourly.drop(columns="End"), 240, now), cfg)
    if h4 is None and cfg.get("require_4h_alignment", True):
        return _unavailable(symbol, ticker, "4-hour history insufficient")

    # The level to break is the last hourly candle that closed before this 15m candle began.
    closed_before = hourly[hourly["End"] <= candle_open]
    if closed_before.empty:
        return _unavailable(symbol, ticker, "No earlier hourly candle")
    level = closed_before.iloc[-1]
    breakout = last["Close"] > level["High"] and prior["Close"] <= level["High"]
    breakdown = last["Close"] < level["Low"] and prior["Close"] >= level["Low"]

    def aligned(side):
        frames = [h1]
        if cfg.get("require_monthly_weekly_daily_alignment", True):
            frames += [m["bias"], w["bias"], d["bias"]]
        if cfg.get("require_4h_alignment", True):
            frames.append(h4)
        return all(f == side for f in frames)

    signal = "WAIT"
    if breakout and aligned("BULLISH"):
        signal = "BUY"
    elif breakdown and cfg["allow_short_signals"] and aligned("BEARISH"):
        signal = "SELL"

    vol_ratio = float(last["VOL_RATIO"]) if pd.notna(last["VOL_RATIO"]) else None
    turnover = _turnover_crore(daily)
    reason = "Confirmed 15m close" if signal != "WAIT" else "No confirmed setup"

    # Quality gates: a setup that fails one is reported as WAIT with the reason.
    if signal != "WAIT":
        block = None
        age = (now - (candle_open + pd.Timedelta(minutes=15))).total_seconds() / 60
        if is_market_open(now, cfg.get("extra_holidays", [])) and age > cfg.get("max_stale_minutes", 30):
            block = f"data is {age:.0f} minutes old"
        elif candle_open.strftime("%H:%M") >= cfg.get("no_new_signals_after", "15:00"):
            block = "too late in the session"
        elif float(last["Close"]) < cfg.get("min_price", 0):
            block = "price below minimum"
        elif turnover < cfg.get("min_avg_turnover_crore", 0):
            block = f"illiquid (Rs {turnover:.1f} cr/day)"
        elif (vol_ratio or 0) < cfg.get("min_volume_ratio", 0):
            block = "weak volume"
        elif cfg.get("require_vwap_side") and (last["Close"] > last["VWAP"]) != (signal == "BUY"):
            block = "wrong side of VWAP"
        if block:
            reason, signal = f"{signal} setup filtered: {block}", "WAIT"

    entry = sl = t1 = t2 = None
    if signal != "WAIT":
        sign = 1 if signal == "BUY" else -1
        price = float(last["Close"])
        risk = float(last["ATR"]) * float(cfg["atr_stop_multiple"])
        entry, sl, t1, t2 = (round_tick(v) for v in (
            price, price - sign * risk, price + sign * risk * cfg["target1_r"],
            price + sign * risk * cfg["target2_r"]))

    side = {"BUY": "BULLISH", "SELL": "BEARISH"}.get(signal)
    confluence = sum(f == side for f in (m["bias"], w["bias"], d["bias"], h4, h1)) if side else 0
    return {
        "symbol": symbol, "ticker": ticker, "signal": signal,
        "monthly": m["bias"], "weekly": w["bias"], "daily": d["bias"],
        "h4": h4 or "N/A", "hourly": h1,
        "rsi": round(float(last["RSI"]), 1), "adx": round(float(last["ADX"]), 1),
        "volume_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
        "turnover_cr": round(turnover, 1),
        "vwap": "ABOVE" if last["Close"] > last["VWAP"] else "BELOW",
        "confluence": confluence,
        # Prices are retained in CSV/history for analysis, not displayed in the HTML table.
        "entry": entry, "sl": sl, "target1": t1, "target2": t2,
        "signal_time": str(candle_open), "reason": reason,
    }

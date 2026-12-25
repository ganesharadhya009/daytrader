import numpy as np
import pandas as pd

def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()

def rsi(close, n=14):
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    # No losses at all is RSI 100, not "unknown".
    return (100 - (100 / (1 + rs))).mask((loss == 0) & (gain > 0), 100.0)

def atr(df, n=14):
    prev_close = df["Close"].shift(1)
    tr = pd.concat([
        df["High"] - df["Low"],
        (df["High"] - prev_close).abs(),
        (df["Low"] - prev_close).abs()
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1/n, adjust=False).mean()

def adx(df, n=14):
    up = df["High"].diff()
    down = -df["Low"].diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    a = atr(df, n).replace(0, np.nan)
    plus_di = 100 * plus_dm.ewm(alpha=1/n, adjust=False).mean() / a
    minus_di = 100 * minus_dm.ewm(alpha=1/n, adjust=False).mean() / a
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.ewm(alpha=1/n, adjust=False).mean()

def add_indicators(df, cfg):
    x = df.copy()
    x["EMA20"] = ema(x["Close"], cfg["ema_fast"])
    x["EMA50"] = ema(x["Close"], cfg["ema_slow"])
    x["RSI"] = rsi(x["Close"], cfg["rsi_length"])
    x["ADX"] = adx(x, cfg["adx_length"])
    x["ATR"] = atr(x, cfg["atr_length"])
    x["VOL_AVG"] = x["Volume"].rolling(cfg["volume_average_length"]).mean()
    x["VOL_RATIO"] = x["Volume"] / x["VOL_AVG"].replace(0, np.nan)
    # Session VWAP, reset each calendar date in exchange local time.
    idx = x.index
    dates = idx.tz_convert("Asia/Kolkata").date if idx.tz is not None else idx.date
    typical = (x["High"] + x["Low"] + x["Close"]) / 3
    pv = typical * x["Volume"]
    x["VWAP"] = pv.groupby(dates).cumsum() / x["Volume"].groupby(dates).cumsum().replace(0, np.nan)
    return x

import io
import time
import requests
import pandas as pd
import yfinance as yf

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "text/csv,*/*"
}

def _read_listing(url: str, series) -> list:
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    df = pd.read_csv(io.BytesIO(response.content))
    df.columns = [str(c).strip().upper() for c in df.columns]
    symbol_col = next((c for c in ["SYMBOL", "TCKRSYMB"] if c in df.columns), None)
    series_col = next((c for c in ["SERIES", "SCTYSRS"] if c in df.columns), None)
    if not symbol_col:
        raise ValueError(f"Could not identify SYMBOL column. CSV columns: {list(df.columns)}")
    if series_col and series:
        df = df[df[series_col].astype(str).str.strip().str.upper().isin(series)]
    symbols = df[symbol_col].dropna().astype(str).str.strip().str.upper()
    return symbols[symbols.str.fullmatch(r"[A-Z0-9&-]+")].tolist()


def load_nse_symbols(csv_url: str, series=("EQ",), sme_url=None) -> pd.DataFrame:
    """NSE equity symbols from NSE's published CSVs; sme_url adds the Emerge (SME) board."""
    pairs = {s: s + ".NS" for s in _read_listing(csv_url, list(series))}
    if sme_url:
        # Yahoo lists NSE Emerge shares as SYMBOL-SM.NS.
        pairs.update({s: s + "-SM.NS" for s in _read_listing(sme_url, ["SM", "ST"])})
    symbols = sorted(pairs)
    return pd.DataFrame({"symbol": symbols, "ticker": [pairs[s] for s in symbols]})


def download_batch(tickers, interval, period="60d"):
    """Yahoo intraday is limited; caller must treat missing/late bars as unavailable."""
    if not tickers:
        return {}
    raw = yf.download(
        tickers=tickers, period=period, interval=interval,
        auto_adjust=False, group_by="ticker", threads=True,
        progress=False, prepost=False, timeout=25
    )
    result = {}
    if raw is None or raw.empty:
        return result
    if isinstance(raw.columns, pd.MultiIndex):
        level0 = set(raw.columns.get_level_values(0))
        for ticker in tickers:
            if ticker in level0:
                part = raw[ticker].copy()
                part = part.dropna(how="all")
                if not part.empty:
                    result[ticker] = normalize_ohlcv(part)
    else:
        part = normalize_ohlcv(raw)
        if not part.empty and len(tickers) == 1:
            result[tickers[0]] = part
    return result

def normalize_ohlcv(df):
    df = df.copy()
    df.columns = [str(c).title() for c in df.columns]
    required = ["Open", "High", "Low", "Close", "Volume"]
    if not all(c in df.columns for c in required):
        return pd.DataFrame()
    df = df[required].dropna(subset=["Open", "High", "Low", "Close"])
    idx = pd.to_datetime(df.index)
    # Yahoo timestamps may be timezone-aware. Keep timezone-aware values for market-session checks.
    df.index = idx
    return df.sort_index()

def fetch_all(ticker_rows, config, interval="15m", period="60d"):
    """Fetch market data in batches; failures are isolated per batch."""
    tickers = ticker_rows["ticker"].tolist()
    batch_size = int(config["batch_size"])
    all_data = {}
    failures = []
    for start in range(0, len(tickers), batch_size):
        batch = tickers[start:start + batch_size]
        try:
            got = download_batch(batch, interval, period)
            all_data.update(got)
            missing = sorted(set(batch) - set(got))
            failures.extend(missing)
        except Exception as exc:
            print(f"Batch failed ({batch[0]}..): {exc}")
            failures.extend(batch)
        time.sleep(float(config["batch_pause_seconds"]))
    return all_data, sorted(set(failures))

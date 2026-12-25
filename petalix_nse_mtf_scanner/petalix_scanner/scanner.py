import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .data_provider import load_nse_symbols, fetch_all
from .report import write_dashboard
from .strategy import evaluate_symbol

ORDER = {"BUY": 0, "SELL": 1, "WAIT": 2, "DATA UNAVAILABLE": 3}


def _cached_history(cache: Path, universe, cfg, name, interval, period, today):
    """Daily and 1h history change slowly: download once a day and reuse the file."""
    path = cache / f"{name}_{today}_{len(universe)}.pkl"
    # Pickle is safe only because this scanner writes these files itself. Do not drop in others' files.
    if path.exists():
        return pd.read_pickle(path)
    data, _ = fetch_all(universe, cfg, interval=interval, period=period)
    for old in cache.glob(f"{name}_*.pkl"):
        old.unlink()
    # Only keep a download that mostly worked, so a throttled run is retried next time.
    if len(data) >= 0.8 * len(universe):
        pd.to_pickle(data, path)
    return data


def _append(db_path: Path, results: pd.DataFrame):
    """Append to the history table, adding columns that older databases do not have."""
    with sqlite3.connect(db_path) as con:
        have = {row[1] for row in con.execute("PRAGMA table_info(scan_results)")}
        if have:
            for col in results.columns:
                if col not in have:
                    con.execute(f'ALTER TABLE scan_results ADD COLUMN "{col}"')
        results.to_sql("scan_results", con, if_exists="append", index=False)


def run_scan(root: Path, cfg: dict):
    tz = ZoneInfo(cfg["market_timezone"])
    started = datetime.now(tz)
    out = root / cfg["output_dir"]
    cache = root / cfg["cache_dir"]
    out.mkdir(exist_ok=True, parents=True)
    cache.mkdir(exist_ok=True, parents=True)

    print(f"[{started:%Y-%m-%d %H:%M:%S %Z}] Loading NSE equity universe...")
    universe = load_nse_symbols(cfg["nse_equity_csv"], cfg.get("series", ["EQ"]),
                                cfg.get("nse_sme_csv") if cfg.get("include_sme") else None)
    if cfg.get("max_symbols", 0):
        universe = universe.head(int(cfg["max_symbols"]))
    print(f"Universe: {len(universe)} symbols")

    today = started.date()
    daily = _cached_history(cache, universe, cfg, "daily", "1d", "2y", today)
    hourly = _cached_history(cache, universe, cfg, "hourly", "1h", "1y", today)
    # 15m last, so it is as fresh as possible when it is judged.
    intraday, _ = fetch_all(universe, cfg, interval="15m", period="60d")

    now = pd.Timestamp(datetime.now(tz))
    rows = []
    for row in universe.itertuples():
        frame = intraday.get(row.ticker)
        if frame is None:
            rows.append({"symbol": row.symbol, "ticker": row.ticker, "signal": "DATA UNAVAILABLE",
                         "reason": "Yahoo returned no usable candles"})
            continue
        try:
            rows.append(evaluate_symbol(row.symbol, row.ticker, frame, daily.get(row.ticker), cfg, now,
                                        history=hourly.get(row.ticker)))
        except Exception as exc:
            rows.append({"symbol": row.symbol, "ticker": row.ticker,
                         "signal": "DATA UNAVAILABLE", "reason": str(exc)})

    results = pd.DataFrame(rows, columns=None if rows else ["symbol", "ticker", "signal", "reason"])
    if "confluence" not in results:
        results["confluence"] = 0
    results["scan_time"] = now.isoformat()
    results["_order"] = results["signal"].map(ORDER)
    results = results.sort_values(["_order", "confluence", "symbol"], ascending=[True, False, True],
                                  na_position="last").drop(columns="_order")
    failed = int((results["signal"] == "DATA UNAVAILABLE").sum())
    csv_path = out / "latest_scan.csv"
    results.to_csv(csv_path, index=False)
    write_dashboard(results, out / "index.html", now, len(universe), failed)

    db_path = root / cfg["database"]
    db_path.parent.mkdir(exist_ok=True, parents=True)
    _append(db_path, results)
    print(f"Dashboard: {out / 'index.html'}")
    print(f"CSV: {csv_path}")
    print(f"Signals: {results['signal'].value_counts().to_dict()}")

# Petalix NSE MTF Scanner — V1 (Yahoo Finance)

## What it does
- Loads NSE equities (series EQ; BE is delivery-only, so it cannot be traded intraday; NSE Emerge SME with `"include_sme": true`) from NSE's CSVs.
- Converts symbols to Yahoo Finance tickers (`SYMBOL.NS`).
- Uses 15-minute candles for execution, 1-hour history for the hourly and 4-hour trend, daily history for M/W/D.
- Builds hourly and 4-hour candles from the 09:15 open (4H = 09:15-13:15 and 13:15-15:30).
- Uses closed candles only.
- Produces `output/index.html`, `output/latest_scan.csv`, and SQLite scan history.

## Signal rule
BUY: last completed month, week and day closed above their pivot; 4H and 1H EMA20 above EMA50; the latest
15m candle is the first to close above the previous completed hourly high. SELL is the mirror image.
Stop = 1.5 x ATR(15m); targets 1R and 2R, rounded to the NSE tick.

## Filters (config.json)
| key | default | effect |
|---|---|---|
| require_4h_alignment | true | the 4H trend must agree |
| min_price | 20 | skip signals on cheaper shares |
| min_avg_turnover_crore | 5 | 20-day average traded value |
| min_volume_ratio | 0 (off) | signal candle volume vs its 20-candle average |
| require_vwap_side | false | BUY above VWAP, SELL below |
| no_new_signals_after | 15:00 | no late entries |
| max_stale_minutes | 30 | reject old Yahoo data while the market is open |
| extra_holidays | [] | holidays after 2026 (`"YYYY-MM-DD"`) |

A filtered setup shows as WAIT with the reason. Short selling a stock in India is intraday only.

## Important data limitations
Yahoo Finance is an unofficial market-data source for this workflow. It can delay, throttle, omit symbols, or return incomplete intraday candles. Its 15-minute intraday history is limited to roughly the last 60 days. This version is for research and paper trading, not live order execution.
Daily and 1-hour history are downloaded once a day and cached in `cache/`. A full-market scan is thousands of
symbols; if it takes longer than 15 minutes, raise `min_avg_turnover_crore` or set `max_symbols`.

## Setup
Python 3.10+ recommended.

### Windows
```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run_scanner.py
```

### Linux/macOS
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run_scanner.py
```

Open `output/index.html` in a browser.

## Test a small universe first
Edit `config.json` and set `"max_symbols": 30`. Set it back to `0` to scan the full loaded universe.

## Scheduling
One scan immediately, then one minute after each 15m candle close, 09:31 to 15:31 IST, on NSE trading days.

## Tests
`python -m unittest discover -s tests`

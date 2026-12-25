# daytrader
daytrader


NSE scanners and a paper-trading dashboard. Nothing here places a live order by default.

- `petalix_nse_mtf_scanner/` - multi-timeframe scanner (M/W/D/4H/1H/15m).
- `day-trader-skill-nse/` - day-trading skill adapted to NSE (MIT, see its LICENSE).
- `reports/` - morning scan, shortlist, dashboard, Telegram messages and market-hours alerts.

## Setup (Windows)

    python -m venv .venv
    .venv\Scripts\pip install -r petalix_nse_mtf_scanner\requirements.txt
    copy reports\telegram.example.json reports\telegram.json   # then fill in your bot token and chat id
    .venv\Scripts\python reports\daily_telegram.py             # morning scan
    .venv\Scripts\python reports\live_alerts.py                # entry alerts, 09:25 to 15:00 IST

Schedule `reports\run_daily.cmd` at 06:00 and `reports\run_live.cmd` at 09:25 on weekdays (Task Scheduler).
Market holidays are listed for 2026 only.

Data comes from Yahoo Finance and NSE. No rule here was profitable after charges in a 60-day backtest;
this is for paper trading and learning, not investment advice.

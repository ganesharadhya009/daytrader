from pathlib import Path
import json
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime
from zoneinfo import ZoneInfo
from petalix_scanner.market import is_trading_day
from petalix_scanner.scanner import run_scan

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text())

def job():
    run_scan(ROOT, CONFIG)

def scheduled_job():
    now = datetime.now(ZoneInfo(CONFIG["market_timezone"]))
    # First 15m candle closes 09:30; the last scan is just after the 15:30 close.
    if is_trading_day(now.date(), CONFIG.get("extra_holidays", [])) and "09:30" <= f"{now:%H:%M}" <= "15:40":
        run_scan(ROOT, CONFIG)

if __name__ == "__main__":
    # Initial run immediately. During market hours refresh every 15 minutes.
    job()
    scheduler = BlockingScheduler(timezone=CONFIG["market_timezone"])
    # One minute after each candle close, so Yahoo has posted it.
    scheduler.add_job(
        scheduled_job,
        CronTrigger(day_of_week="mon-fri", hour="9-15", minute="1,16,31,46",
                    timezone=CONFIG["market_timezone"]),
        max_instances=1,
        coalesce=True
    )
    print("Petalix scanner scheduler started. Ctrl+C to stop.")
    scheduler.start()

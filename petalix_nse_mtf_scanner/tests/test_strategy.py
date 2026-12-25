import json
import unittest
from pathlib import Path

import pandas as pd

from petalix_scanner.market import is_trading_day, round_tick, session_candles
from petalix_scanner.strategy import _period_state, evaluate_symbol

CFG = json.loads((Path(__file__).parents[1] / "config.json").read_text())
TZ = "Asia/Kolkata"


def frame(index, close):
    c = pd.Series(close, index=index, dtype=float)
    return pd.DataFrame({"Open": c, "High": c + 0.1, "Low": c - 0.5, "Close": c, "Volume": 1_000_000}, index=index)


def slots(days, minutes):
    out = []
    for d in days:
        start = pd.Timestamp(f"{d.date()} 09:15", tz=TZ)
        out += list(pd.date_range(start, pd.Timestamp(f"{d.date()} 15:29", tz=TZ), freq=f"{minutes}min", tz=TZ))
    return pd.DatetimeIndex(out)


class Candles(unittest.TestCase):
    def test_hourly_is_anchored_at_the_open_and_waits_for_the_close(self):
        x = frame(pd.date_range("2026-12-23 09:15", periods=8, freq="15min", tz=TZ), range(8))
        got = session_candles(x, 60, pd.Timestamp("2026-12-23 11:00", tz=TZ))
        self.assertEqual([t.strftime("%H:%M") for t in got.index], ["09:15"])
        self.assertEqual(got["Close"].iloc[0], 3)

    def test_four_hour_gives_two_candles_a_day(self):
        x = frame(slots(pd.bdate_range("2026-12-23", periods=1), 60), range(7))
        got = session_candles(x, 240, pd.Timestamp("2026-12-23 16:00", tz=TZ))
        self.assertEqual([t.strftime("%H:%M") for t in got["End"]], ["13:15", "15:30"])

    def test_daily_bias_uses_yesterday(self):
        x = frame(pd.bdate_range("2026-12-01", "2026-12-23"), range(17))
        now = pd.Timestamp("2026-12-23 11:00", tz=TZ)
        yesterday = x.loc["2026-12-22"]
        want = (yesterday.High + yesterday.Low + yesterday.Close) / 3
        self.assertAlmostEqual(_period_state(x, "D", now)["pivot"], want)

    def test_calendar_and_ticks(self):
        self.assertFalse(is_trading_day(pd.Timestamp("2026-12-25").date()))
        self.assertTrue(is_trading_day(pd.Timestamp("2026-12-24").date()))
        self.assertEqual(round_tick(1234.56), 1234.6)


class Signal(unittest.TestCase):
    def run_case(self, now="2026-12-23 11:00", **cfg):
        days = pd.bdate_range("2025-12-01", "2026-12-22")
        daily = frame(days, [100 + i for i in range(len(days))])
        hist = frame(slots(days[-150:], 60), [200 + i * 0.1 for i in range(len(slots(days[-150:], 60)))])
        recent = slots(days[-10:], 15)
        recent = recent.append(pd.date_range("2026-12-23 09:15", periods=7, freq="15min", tz=TZ))
        close = [300 + i * 0.05 for i in range(len(recent))]
        close[-7:] = [close[-8]] * 6 + [close[-8] + 5]  # flat, then a breakout on the 10:45 candle
        return evaluate_symbol("X", "X.NS", frame(recent, close), daily, dict(CFG, **cfg),
                               pd.Timestamp(now, tz=TZ), history=hist)

    def test_breakout_with_every_frame_up_is_a_buy(self):
        r = self.run_case()
        self.assertEqual((r["signal"], r["h4"], r["confluence"]), ("BUY", "BULLISH", 5), r)
        self.assertLess(r["sl"], r["entry"])

    def test_filtered_setup_says_why(self):
        r = self.run_case(min_avg_turnover_crore=100000)
        self.assertEqual(r["signal"], "WAIT")
        self.assertIn("illiquid", r["reason"])

    def test_old_data_is_not_a_signal(self):
        self.assertIn("minutes old", self.run_case(now="2026-12-23 14:00")["reason"])


if __name__ == "__main__":
    unittest.main()

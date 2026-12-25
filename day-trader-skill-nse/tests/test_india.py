import datetime
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "trader-common"))
import nse  # noqa: E402


def load(folder, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / folder / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Market(unittest.TestCase):
    def test_symbols(self):
        self.assertEqual(nse.yahoo("reliance"), "RELIANCE.NS")
        self.assertEqual(nse.url_symbol("M&M"), "M%26M.NS")
        self.assertEqual(nse.bare("NSE:TCS"), "TCS")
        self.assertEqual(nse.yahoo("XYZ.BO"), "XYZ.BO")

    def test_clock_and_calendar(self):
        scan = load("trader-scanner", "scan")
        self.assertEqual(scan.parse_now("2026-12-24 09:15"), datetime.datetime(2026, 12, 24, 3, 45))
        self.assertEqual(scan.session(datetime.date(2026, 12, 24)), (nse.OPEN, nse.CLOSE))
        self.assertIsNone(scan.session(datetime.date(2026, 12, 25)))

    def test_charges(self):
        # 100 shares bought at 1000 and sold at 1010 on Zerodha intraday
        self.assertAlmostEqual(nse.round_trip_charges(1000, 1010, 100), 82.6, delta=0.5)

    def test_universe_parsing(self):
        scan = load("trader-scanner", "scan")
        text = "SYMBOL,NAME OF COMPANY, SERIES\nTCS,Tata,EQ\nGSEC,Bond,GS\n"
        self.assertEqual(scan.parse_listing(text, ("EQ",)), {"TCS": "Tata"})

    def test_stop_sits_on_the_tick_grid(self):
        ex = load("trader-exit", "exit")
        self.assertEqual(str(ex.floor_tick("1234.57")), "1234.50")


class Broker(unittest.TestCase):
    ORDER = {"symbol": "M&M", "side": "buy", "qty": "13", "type": "market",
             "stop_loss_stop_price": "2995", "take_profit_limit_price": "3010"}

    def test_kite_calls(self):
        calls = load("trader-broker", "ticket").tool_input(self.ORDER)
        self.assertEqual([(c["transaction_type"], c["order_type"]) for c in calls],
                         [("BUY", "MARKET"), ("SELL", "SL-M"), ("SELL", "LIMIT")])
        self.assertTrue(all(c["product"] == "MIS" and c["quantity"] == 13 for c in calls))

    def test_a_yes_naming_another_long_symbol_is_refused(self):
        t = load("trader-broker", "ticket")
        check = next(f for n, f in vars(t).items()
                     if callable(f) and "batch_symbols" in getattr(getattr(f, "__code__", None), "co_varnames", ()))
        ok, why = check("yes buy HDFCBANK", self.ORDER, ["M&M", "HDFCBANK"])
        self.assertFalse(ok, why)
        self.assertTrue(check("yes", self.ORDER, ["M&M", "HDFCBANK"])[0])


class TimeMachine(unittest.TestCase):
    def test_opens_at_0915_and_fills_small_gaps(self):
        tm = load("trader-timemachine", "timemachine")
        self.assertEqual(tm.OPEN_MIN, 555)
        bar = {"date": "d", "slot": 0, "start": "09:15", "o": 1, "h": 2, "l": 1, "c": 2, "v": 5}
        day = {i: dict(bar, slot=i) for i in range(75) if i != 73}
        full = tm.fill_gaps(day)
        self.assertEqual((len(full), full[73]["h"], full[73]["v"]), (75, 2, 0))
        self.assertIsNone(tm.fill_gaps({i: bar for i in range(60)}))


class Deals(unittest.TestCase):
    def test_parse_and_filter(self):
        deals = load("trader-deals", "deals")
        text = ("Date,Symbol,Security Name,Client Name,Buy/Sell,Quantity Traded,Trade Price / Wght. Avg. Price\n"
                "24-DEC-2026,TCS,Tata,SOME FUND,BUY,1000,3200.50\n")
        rows = deals.parse(text, "bulk")
        self.assertEqual(deals.select(rows, ["TCS"])[0]["qty"], 1000)
        self.assertEqual(deals.select(rows, ["INFY"]), [])
        self.assertEqual(deals.parse("NO RECORDS\n", "bulk"), [])


if __name__ == "__main__":
    unittest.main()

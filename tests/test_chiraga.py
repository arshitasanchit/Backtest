import unittest
from datetime import date

from backtest_prep.chiraga import _expiry, _timestamp
from backtest_prep.greeks import black_scholes_delta
from backtest_prep.models import Quote
from backtest_prep.research import monthly_expiry_for_date
from backtest_prep.strategies.max_pain import _entry_window
from backtest_prep.models import ChainSnapshot


class ChiragaTests(unittest.TestCase):
    def test_timestamp_and_expiry_parsing(self):
        self.assertEqual(_timestamp("202609300915"), "2026-09-30 09:15:00")
        self.assertEqual(_expiry("29-Sep-2026"), "2026-09-29")

    def test_monthly_calendar(self):
        self.assertEqual(monthly_expiry_for_date(date(2026, 9, 15)), date(2026, 9, 29))
        self.assertEqual(monthly_expiry_for_date(date(2026, 9, 30)), date(2026, 10, 27))
        self.assertEqual(monthly_expiry_for_date(date(2026, 8, 17)), date(2026, 8, 25))

    def test_delta_sign_and_ltp_fallback(self):
        call = black_scholes_delta(24000, 24000, "2026-09-29", "2026-09-15 09:30:00", 20, "CE")
        put = black_scholes_delta(24000, 24000, "2026-09-29", "2026-09-15 09:30:00", 20, "PE")
        self.assertGreater(call, 0)
        self.assertLess(put, 0)
        self.assertAlmostEqual(call - put, 1)
        quote = Quote("2026-09-15 09:30:00", "NIFTY", "2026-09-29", 24000, "CE", last=12.5)
        self.assertEqual(quote.mid, 12.5)

    def test_late_entry_is_explicit(self):
        snapshot = ChainSnapshot(
            "2026-09-15 15:16:00",
            "NIFTY",
            "2026-09-29",
            24000,
            (Quote("2026-09-15 15:16:00", "NIFTY", "2026-09-29", 25200, "CE", last=10),),
        )
        self.assertFalse(_entry_window(snapshot))
        self.assertTrue(_entry_window(snapshot, allow_late_entry=True))


if __name__ == "__main__":
    unittest.main()

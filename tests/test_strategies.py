import unittest

from backtest_prep.models import ChainSnapshot, Quote
from backtest_prep.strategies.bhairava import backtest_bhairava, evaluate_visible_invariant
from backtest_prep.strategies.common import IncompleteRuleError
from backtest_prep.strategies.jade_lizard import select_jade_lizard, settle_jade_lizard
from backtest_prep.strategies.max_pain import calculate_max_pain, select_max_pain_call


def quote(strike, option_type, bid, ask, delta=None, oi=0):
    return Quote(
        timestamp="2026-01-15 09:30",
        underlying="NIFTY",
        expiry="2026-01-29",
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        last=(bid + ask) / 2,
        oi=oi,
        volume=100,
        delta=delta,
    )


def snapshot(quotes, timestamp="2026-01-15 09:30", spot=24000):
    return ChainSnapshot(timestamp, "NIFTY", "2026-01-29", spot, tuple(quotes))


class JadeTests(unittest.TestCase):
    def test_selection_and_settlement(self):
        entry = snapshot(
            [
                quote(23800, "PE", 100, 110, 0.20),
                quote(24200, "CE", 95, 105, 0.30),
                quote(24300, "CE", 100, 110, 0.40),
                quote(24400, "CE", 140, 160, 0.45),
            ]
        )
        selection = select_jade_lizard(entry, 10)
        self.assertIsNotNone(selection)
        self.assertEqual(selection.metadata["call_width"], 100)
        self.assertEqual(selection.metadata["credit"], 100)
        exit_snapshot = snapshot(
            [
                quote(23800, "PE", 75, 85),
                quote(24200, "CE", 115, 125),
                quote(24300, "CE", 125, 135),
                quote(24400, "CE", 150, 170),
            ],
            timestamp="2026-01-20 15:15",
        )
        trade = settle_jade_lizard(selection, exit_snapshot, fees=20)
        self.assertEqual(trade.gross_pnl, 300)
        self.assertEqual(trade.net_pnl, 280)

    def test_no_qualifying_width(self):
        entry = snapshot(
            [
                quote(23800, "PE", 100, 110, 0.20),
                quote(24200, "CE", 95, 105, 0.30),
                quote(24300, "CE", 200, 220, 0.40),
            ]
        )
        self.assertIsNone(select_jade_lizard(entry, 10))


class MaxPainTests(unittest.TestCase):
    def test_max_pain_and_call_selection(self):
        quotes = []
        for strike, call_oi, put_oi in [(23900, 100, 1000), (24000, 1000, 100), (24100, 100, 100)]:
            quotes.append(quote(strike, "CE", 90, 110, oi=call_oi))
            quotes.append(quote(strike, "PE", 90, 110, oi=put_oi))
        quotes.append(quote(25200, "CE", 10, 20, oi=0))
        entry = snapshot(quotes, timestamp="2026-01-15 15:00")
        self.assertEqual(calculate_max_pain(entry), 24000)
        selection = select_max_pain_call(entry, 10)
        self.assertIsNotNone(selection)
        self.assertEqual(selection.legs[0].quote.strike, 25200)

    def test_entry_window_is_enforced(self):
        entry = snapshot([quote(25200, "CE", 10, 20)], timestamp="2026-01-15 09:30")
        self.assertIsNone(select_max_pain_call(entry, 10))


class BhairavaTests(unittest.TestCase):
    @unittest.skip("incomplete rules and raw data")
    def test_visible_invariant_and_blocked_backtest(self):
        self.assertTrue(evaluate_visible_invariant(0.06, 60, 2.5))
        self.assertFalse(evaluate_visible_invariant(0.04, 60, 2.5))
        with self.assertRaises(IncompleteRuleError):
            backtest_bhairava()


if __name__ == "__main__":
    unittest.main()

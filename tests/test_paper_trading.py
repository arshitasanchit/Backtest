import unittest
from dataclasses import replace

from backtest_prep.models import ChainSnapshot, Quote
from backtest_prep.paper_trading import PaperTradingBot
from backtest_prep.strategies.max_pain import calculate_max_pain


def quote(strike, option_type, mid, timestamp, expiry, oi=100):
    return Quote(
        timestamp=timestamp,
        underlying="NIFTY",
        expiry=expiry,
        strike=strike,
        option_type=option_type,
        bid=mid - 0.5,
        ask=mid + 0.5,
        last=mid,
        oi=oi,
        volume=100,
    )


def entry_snapshot():
    timestamp = "2026-01-15 15:00:00"
    expiry = "2026-01-29"
    quotes = []
    for strike, call_oi, put_oi in [(23900, 100, 1000), (24000, 1000, 100), (24100, 100, 100)]:
        quotes.append(quote(strike, "CE", 100, timestamp, expiry, call_oi))
        quotes.append(quote(strike, "PE", 100, timestamp, expiry, put_oi))
    quotes.append(quote(25200, "CE", 20, timestamp, expiry, 0))
    return ChainSnapshot(timestamp, "NIFTY", expiry, 23000, tuple(quotes), forward=24000)


def exit_snapshot():
    timestamp = "2026-01-29 15:15:00"
    expiry = "2026-01-29"
    return ChainSnapshot(timestamp, "NIFTY", expiry, 23000, (quote(25200, "CE", 5, timestamp, expiry, 0),))


class PaperTradingTests(unittest.TestCase):
    def test_paper_bot_uses_frozen_rules_and_simulated_cash(self):
        entry = entry_snapshot()
        self.assertEqual(calculate_max_pain(entry), 24000)
        bot = PaperTradingBot(
            lot_size=65,
            official_expiries={"2026-01-29"},
            initial_cash=100000,
            costs_per_order=20,
            margin_per_lot=1000,
        )
        result = bot.run([entry, exit_snapshot()])
        self.assertEqual(len(result["closed_trades"]), 1)
        trade = result["closed_trades"][0]
        self.assertEqual(trade["gross_pnl"], 975)
        self.assertEqual(trade["fees"], 40)
        self.assertEqual(trade["net_pnl"], 935)
        self.assertEqual(result["cash_balance"], 100935)
        self.assertEqual(result["open_positions"], [])
        self.assertEqual(result["metrics"]["net_pnl"], 935)

    def test_late_entry_is_not_allowed(self):
        entry = replace(entry_snapshot(), timestamp="2026-01-15 15:01:00")
        bot = PaperTradingBot(65, {"2026-01-29"})
        result = bot.run([entry])
        self.assertEqual(result["closed_trades"], [])
        self.assertEqual(result["open_positions"], [])

    def test_missing_exit_quote_leaves_paper_position_open(self):
        timestamp = "2026-01-29 15:15:00"
        expiry = "2026-01-29"
        bad_exit = ChainSnapshot(
            timestamp,
            "NIFTY",
            expiry,
            23000,
            (quote(25250, "CE", 5, timestamp, expiry, 0),),
        )
        bot = PaperTradingBot(65, {"2026-01-29"})
        result = bot.run([entry_snapshot(), bad_exit])
        self.assertEqual(result["closed_trades"], [])
        self.assertEqual(len(result["open_positions"]), 1)
        self.assertTrue(any(event.get("reason") == "exit_quote_missing" for event in result["events"]))


if __name__ == "__main__":
    unittest.main()

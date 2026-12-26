import unittest

from backtest_prep.published import validate_published_backtest


def detail():
    return {
        "entry": {"id": "synthetic", "symbol": "NIFTY"},
        "result": {
            "stats": {
                "trades": 3,
                "wins": 2,
                "losses": 1,
                "strike_rate": 200 / 3,
                "total_pnl": 80,
            },
            "n_trades": 3,
            "tr": [
                ["2026-01-01 15:00", "2026-01-15 15:15", 100, "monthly expiry"],
                ["2026-01-02 15:00", "2026-01-16 15:15", -40, "monthly expiry"],
                ["2026-01-03 15:00", "2026-01-17 15:15", 20, "monthly expiry"],
            ],
            "window": ["2026-01-01", "2026-01-31"],
        },
        "charges": {
            "orders": [2, 2, 2],
            "orders_total": 6,
            "brokerage_per_order": 20,
            "tax": [1, 2, 3],
            "taxes_total": 6,
            "slippage": {"per_fill": 2, "fills": 6, "measured_total": 12},
        },
    }


class PublishedTests(unittest.TestCase):
    def test_ledger_and_costs_reconcile(self):
        result = validate_published_backtest(detail(), published_after_costs=-52)
        self.assertEqual(result["metrics"]["trades"], 3)
        self.assertEqual(result["metrics"]["wins"], 2)
        self.assertAlmostEqual(result["metrics"]["gross_pnl"], 80)
        self.assertAlmostEqual(result["costs"]["legacy_after_costs"], -52)
        self.assertAlmostEqual(result["costs"]["full_after_costs"], -58)
        self.assertTrue(result["all_checks_pass"])

    def test_published_after_cost_mismatch_is_reported(self):
        result = validate_published_backtest(detail(), published_after_costs=0)
        self.assertFalse(result["checks"]["published_after_matches_legacy"])
        self.assertFalse(result["all_checks_pass"])


if __name__ == "__main__":
    unittest.main()

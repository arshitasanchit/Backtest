import unittest

from backtest_prep.metrics import compute_metrics
from backtest_prep.models import Trade


class MetricsTests(unittest.TestCase):
    def test_metrics(self):
        trades = [
            Trade("synthetic", "2026-01-01 09:30", "2026-01-01 10:30", "TEST", 10, 100, 10),
            Trade("synthetic", "2026-01-02 09:30", "2026-01-02 10:30", "TEST", 10, -40, 5),
            Trade("synthetic", "2026-01-03 09:30", "2026-01-03 10:30", "TEST", 10, 20, 0),
        ]
        result = compute_metrics(trades)
        self.assertEqual(result["trades"], 3)
        self.assertEqual(result["wins"], 2)
        self.assertEqual(result["losses"], 1)
        self.assertAlmostEqual(result["win_rate_pct"], 200 / 3)
        self.assertAlmostEqual(result["net_pnl"], 65)
        self.assertAlmostEqual(result["max_drawdown"], 45)
        self.assertAlmostEqual(result["profit_factor"], 110 / 45)

    def test_empty_metrics(self):
        result = compute_metrics([])
        self.assertEqual(result["trades"], 0)
        self.assertIsNone(result["profit_factor"])


if __name__ == "__main__":
    unittest.main()

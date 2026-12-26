import unittest

from backtest_prep.market_scan import ScanFilters, rank_candidates


def candidate(
    identifier,
    premium,
    net_pnl,
    *,
    side="buy",
    lot_size=100,
    costs=10,
    volume=10000,
    oi=100000,
    bid=9.8,
    ask=10.2,
    max_drawdown=20,
    margin_required=None,
    max_loss=None,
):
    row = {
        "id": identifier,
        "underlying": "NIFTY",
        "expiry": "2026-01-29",
        "strike": 24000,
        "option_type": "CE",
        "side": side,
        "premium": premium,
        "lot_size": lot_size,
        "costs": costs,
        "volume": volume,
        "oi": oi,
        "bid": bid,
        "ask": ask,
        "net_pnl": net_pnl,
        "max_drawdown": max_drawdown,
    }
    if side == "sell":
        row["margin_required"] = margin_required if margin_required is not None else 1000
    if max_loss is not None:
        row["max_loss"] = max_loss
    return row


class MarketScanTests(unittest.TestCase):
    def test_ranking_uses_capital_efficiency_and_liquidity_not_cheapest_premium(self):
        cheap = candidate("cheap", 1, 5, volume=0, oi=0, bid=None, ask=None, max_drawdown=5)
        efficient = candidate("efficient", 10, 200, costs=20, max_drawdown=50)
        larger = candidate("larger", 20, 300, costs=20, max_drawdown=100, bid=19.8, ask=20.2)
        result = rank_candidates(
            [cheap, efficient, larger],
            ScanFilters(min_volume=100, min_oi=1000, require_quotes=True),
        )
        self.assertEqual([row["id"] for row in result["ranking"]], ["efficient", "larger"])
        self.assertIn("cheap", {row["id"] for row in result["excluded"]})
        self.assertAlmostEqual(result["ranking"][0]["capital_required"], 1020)

    def test_open_ended_selling_requires_explicit_opt_in(self):
        naked = candidate("naked", 5, 100, side="sell", costs=20, margin_required=1000)
        blocked = rank_candidates([naked])
        self.assertEqual(blocked["ranking"], [])
        self.assertIn("open_ended_risk_not_allowed", blocked["excluded"][0]["exclusion_reasons"])
        allowed = rank_candidates([naked], ScanFilters(allow_open_ended=True))
        self.assertEqual(allowed["ranking"][0]["loss_risk"], "open_ended")
        self.assertIsNone(allowed["ranking"][0]["max_loss"])
        self.assertEqual(allowed["ranking"][0]["capital_required"], 1020)

    def test_wide_spread_is_excluded(self):
        wide = candidate("wide", 10, 100, bid=9, ask=11)
        result = rank_candidates([wide], ScanFilters(max_spread_pct=5, require_quotes=True))
        self.assertEqual(result["ranking"], [])
        self.assertIn("spread_above_maximum", result["excluded"][0]["exclusion_reasons"])

    def test_empty_input(self):
        result = rank_candidates([])
        self.assertEqual(result["ranking"], [])
        self.assertEqual(result["excluded"], [])


if __name__ == "__main__":
    unittest.main()

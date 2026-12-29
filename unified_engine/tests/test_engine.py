"""Basic tests for the unified engine."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest


class TestEngineImports(unittest.TestCase):
    """Test that all engine modules can be imported."""

    def test_options_payoff(self):
        from options_payoff import jade_lizard_payoff, iron_condor_payoff
        self.assertTrue(callable(jade_lizard_payoff))

    def test_enhanced_metrics(self):
        from enhanced_metrics import calc_metrics
        self.assertTrue(callable(calc_metrics))

    def test_risk_xray(self):
        from risk_xray import compute_risk_xray
        self.assertTrue(callable(compute_risk_xray))

    def test_regime(self):
        from regime import detect_regimes
        self.assertTrue(callable(detect_regimes))

    def test_indian_costs(self):
        from indian_costs import IndianCostModel
        model = IndianCostModel()
        self.assertIsNotNone(model)

    def test_analytics(self):
        from analytics import analyze_option_chain
        self.assertTrue(callable(analyze_option_chain))

    def test_data_sources(self):
        from data_sources.factory import DataSourceFactory
        self.assertTrue(hasattr(DataSourceFactory, 'list_available'))

    def test_strategies(self):
        from strategy_engine_enhanced import list_strategies
        strategies = list_strategies()
        self.assertGreater(len(strategies), 0)
        self.assertIn('jade_lizard', strategies)

    def test_vwap_strategies(self):
        from vwap_strategies import list_vwap_strategies
        strategies = list_vwap_strategies()
        self.assertGreater(len(strategies), 0)

    def test_paper_trading(self):
        from paper_trading import PaperBroker, OrderRequest, OrderSide
        broker = PaperBroker(initial_capital=100000, data_source=None)
        self.assertEqual(broker.capital, 100000)

    def test_backtest(self):
        from backtest import OptionsBacktestEngine
        engine = OptionsBacktestEngine()
        self.assertEqual(engine.initial_capital, 100000)

    def test_advanced_analytics(self):
        from advanced_analytics import compare_to_benchmark, monte_carlo_test
        self.assertTrue(callable(compare_to_benchmark))
        self.assertTrue(callable(monte_carlo_test))


class TestPayoffCalculation(unittest.TestCase):
    """Test payoff calculations."""

    def test_jade_lizard_payoff(self):
        from options_payoff import jade_lizard_payoff
        report = jade_lizard_payoff(atm_strike=24000, entry_spot=24000)
        self.assertIsNotNone(report)
        self.assertGreater(len(report.breakevens), 0)

    def test_iron_condor_payoff(self):
        from options_payoff import iron_condor_payoff
        report = iron_condor_payoff(atm_strike=24000, entry_spot=24000)
        self.assertIsNotNone(report)

    def test_straddle_payoff(self):
        from options_payoff import straddle_payoff
        report = straddle_payoff(atm_strike=24000, entry_spot=24000)
        self.assertIsNotNone(report)
        self.assertTrue(report.profit_unbounded)  # Straddle has unlimited profit


class TestIndianCosts(unittest.TestCase):
    """Test Indian cost model."""

    def test_cost_calculation(self):
        from indian_costs import IndianCostModel, Segment
        model = IndianCostModel()
        costs = model.round_trip_cost(Segment.INDEX_OPTIONS, 100, 100, 25)
        self.assertGreater(costs.total, 0)

    def test_cost_breakdown(self):
        from indian_costs import IndianCostModel, Segment
        model = IndianCostModel()
        costs = model.round_trip_cost(Segment.INDEX_OPTIONS, 100, 100, 25)
        breakdown = costs.as_dict()
        self.assertIn('total', breakdown)
        self.assertIn('brokerage', breakdown)
        self.assertIn('stt', breakdown)


if __name__ == '__main__':
    unittest.main()

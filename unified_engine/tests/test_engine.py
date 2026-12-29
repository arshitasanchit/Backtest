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

    def test_order_book(self):
        from order_book import OrderBook, OrderBookLevel
        self.assertTrue(hasattr(OrderBook, 'from_nse_quote'))

    def test_lane_rsi2(self):
        from lane_rsi2 import backtest, compute_indicators, block_report
        self.assertTrue(callable(backtest))
        self.assertTrue(callable(compute_indicators))
        self.assertTrue(callable(block_report))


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


class TestOrderBook(unittest.TestCase):
    """Test order book parsing and investigation tools."""

    def _sample_quote(self):
        return {
            "orderBook": {
                "buyPrice1": 764.75, "buyQuantity1": 459,
                "buyPrice2": 764.70, "buyQuantity2": 538,
                "buyPrice3": 764.65, "buyQuantity3": 1961,
                "buyPrice4": 764.60, "buyQuantity4": 1817,
                "buyPrice5": 764.55, "buyQuantity5": 1690,
                "sellPrice1": 764.90, "sellQuantity1": 266,
                "sellPrice2": 764.95, "sellQuantity2": 281,
                "sellPrice3": 765.00, "sellQuantity3": 18581,
                "sellPrice4": 765.05, "sellQuantity4": 402,
                "sellPrice5": 765.10, "sellQuantity5": 595,
                "lastPrice": 764.90,
                "totalBuyQuantity": 1843195,
                "totalSellQuantity": 1585689,
            }
        }

    def test_parse_nse_quote(self):
        from order_book import OrderBook
        book = OrderBook.from_nse_quote("TEST", self._sample_quote())
        self.assertEqual(book.symbol, "TEST")
        self.assertEqual(len(book.bids), 5)
        self.assertEqual(len(book.asks), 5)
        self.assertEqual(book.last_price, 764.90)
        self.assertEqual(book.best_bid.price, 764.75)
        self.assertEqual(book.best_ask.price, 764.90)

    def test_imbalance(self):
        from order_book import OrderBook
        book = OrderBook.from_nse_quote("TEST", self._sample_quote())
        # Visible levels: bids 459+538+1961+1817+1690 = 6465, asks 266+281+18581+402+595 = 20125
        expected = 6465 / (6465 + 20125) * 100
        self.assertAlmostEqual(book.imbalance(), expected, places=2)

    def test_spread(self):
        from order_book import OrderBook
        book = OrderBook.from_nse_quote("TEST", self._sample_quote())
        absolute, pct = book.spread()
        self.assertAlmostEqual(absolute, 0.15, places=2)
        self.assertGreater(pct, 0)

    def test_support_resistance(self):
        from order_book import OrderBook
        book = OrderBook.from_nse_quote("TEST", self._sample_quote())
        sr = book.support_resistance()
        # Largest bid concentration: 1961 @ 764.65; largest ask: 18581 @ 765.00
        self.assertEqual(sr["support"][0]["price"], 764.65)
        self.assertEqual(sr["resistance"][0]["price"], 765.00)

    def test_large_orders(self):
        from order_book import OrderBook
        book = OrderBook.from_nse_quote("TEST", self._sample_quote())
        flagged = book.large_orders()
        ask_levels = [l for l in flagged if l["side"] == "ask"]
        self.assertTrue(any(l["price"] == 765.00 for l in ask_levels))

    def test_signal_and_summary(self):
        from order_book import OrderBook
        book = OrderBook.from_nse_quote("TEST", self._sample_quote())
        summary = book.summary()
        self.assertIn("imbalance_pct", summary)
        self.assertIn("signal", summary)
        self.assertIn(summary["signal"], {"bullish", "bearish", "neutral", "wide_spread_avoid"})

    def test_empty_book(self):
        from order_book import OrderBook
        book = OrderBook(symbol="EMPTY")
        self.assertEqual(book.imbalance(), 50.0)
        self.assertEqual(book.spread(), (0.0, 0.0))
        self.assertEqual(book.signal(), "neutral")


class TestLaneRsi2(unittest.TestCase):
    """Test Lane RSI(2) strategy module."""

    def _synthetic_df(self):
        import pandas as pd
        import numpy as np
        dates = pd.bdate_range('2020-01-01', periods=260)
        close = list(np.linspace(100, 120, 200))
        close += [80, 74, 78, 85, 92, 100]  # sharp dip then recovery
        close += list(np.linspace(102, 130, 260 - len(close)))
        close = close[:260]
        df = pd.DataFrame({
            'Open': close, 'High': [c + 1 for c in close],
            'Low': [c - 1 for c in close], 'Close': close,
            'Volume': [1000] * 260,
        }, index=dates)
        df.index.name = 'Date'
        return df

    def test_indicators(self):
        import pandas as pd
        from lane_rsi2 import compute_indicators
        df = compute_indicators(self._synthetic_df())
        self.assertIn('rsi2', df.columns)
        self.assertIn('sma200', df.columns)
        expected = df['Close'].rolling(200).mean()
        pd.testing.assert_series_equal(df['sma200'], expected,
                                       check_names=False)

    def test_backtest_structure_and_no_lookahead(self):
        from lane_rsi2 import backtest
        result = backtest(self._synthetic_df())
        self.assertIn('trades', result)
        self.assertIn('summary', result)
        for key in ('trades', 'win_rate', 'net_pnl', 'max_drawdown'):
            self.assertIn(key, result['summary'])
        for t in result['trades']:
            self.assertGreater(t['entry_date'], t['signal_date'],
                               'entry must be after signal (no lookahead)')
            self.assertIn('net', t)

    def test_block_report(self):
        from lane_rsi2 import block_report
        trades = [
            {'year': 2017, 'net': 100.0},
            {'year': 2018, 'net': -50.0},
            {'year': 2020, 'net': 200.0},
            {'year': 2023, 'net': 300.0},
        ]
        blocks = block_report(trades)
        self.assertEqual(blocks[0], 50.0)   # 2017-2018
        self.assertEqual(blocks[1], 200.0)  # 2019-2021
        self.assertEqual(blocks[2], 300.0)  # 2022-2024

    def test_drawdown_barrier_halts_entries(self):
        from lane_rsi2 import backtest
        result = backtest(self._synthetic_df(), max_drawdown_pct=0.0)
        self.assertEqual(result['summary']['trades'], 0)
        self.assertTrue(result['summary']['halted'])

    def test_daily_loss_barrier_blocks_entries(self):
        from lane_rsi2 import backtest
        result = backtest(self._synthetic_df(), max_daily_loss_pct=0.0)
        self.assertEqual(result['summary']['trades'], 0)


if __name__ == '__main__':
    unittest.main()

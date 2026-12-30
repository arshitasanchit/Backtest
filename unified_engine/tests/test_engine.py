import csv
import gzip
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from indian_costs import IndianCostModel, ProductType, Segment
from metadata_builder import build_metadata_candidates, write_metadata_candidates
from unverified_hellomohan import load_hellomohan_frames
from unverified_senthil_kaggle import load_senthil_kaggle_frames
from unverified_session_logs import load_session_log_frames
from max_pain_call_writing import (
    NoOpportunity,
    OfficialMetadata,
    backtest,
    best_daily_by_symbol,
    best_daily_opportunities,
    calculate_max_pain,
    evaluate_snapshot,
    list_strategies,
    load_chain_csv,
    load_metadata_csv,
    scan_snapshots,
)


class TestMaxPainCallWriting(unittest.TestCase):
    def setUp(self):
        self.expiry = date(2026, 4, 28)
        self.strikes = tuple(float(value) for value in range(22000, 26001, 50))
        self.metadata = OfficialMetadata(
            expiry=self.expiry,
            lot_size=65,
            listed_strikes=self.strikes,
            contract_type="monthly",
            symbol="NIFTY",
            segment="INDEX_OPTIONS",
        )

    def make_frame(
        self,
        timestamp="2026-04-16T15:00:00+05:30",
        spot=24000,
        future=None,
        bid=10,
        symbol="NIFTY",
        segment="INDEX_OPTIONS",
        lot_size=65,
    ):
        rows = []
        for strike in self.strikes:
            rows.append(
                {
                    "timestamp": timestamp,
                    "expiry": str(self.expiry),
                    "symbol": symbol,
                    "segment": segment,
                    "lot_size": lot_size,
                    "strike": strike,
                    "spot": spot,
                    "future": future if future is not None else np.nan,
                    "ce_oi": 1000 if strike == 22000 else 0,
                    "pe_oi": 2000 if strike == 25000 else 0,
                    "ce_bid": bid if strike == 25850 else 1.0,
                    "ce_ask": 1.2,
                    "ce_last": 1.1,
                    "pe_bid": 1.0,
                    "pe_ask": 1.2,
                    "pe_last": 1.1,
                }
            )
        return pd.DataFrame(rows)

    def make_exit(self, timestamp, ask=0.05, symbol="NIFTY", segment="INDEX_OPTIONS"):
        return pd.DataFrame(
            [
                {
                    "timestamp": timestamp,
                    "expiry": str(self.expiry),
                    "symbol": symbol,
                    "segment": segment,
                    "lot_size": 65,
                    "strike": 25850,
                    "ce_oi": 0,
                    "pe_oi": 0,
                    "ce_ask": ask,
                }
            ]
        )

    def stock_metadata(self):
        return OfficialMetadata(
            expiry=self.expiry,
            lot_size=65,
            listed_strikes=self.strikes,
            contract_type="monthly",
            symbol="RELIANCE",
            segment="STOCK_OPTIONS",
        )

    def test_only_this_strategy_is_registered(self):
        self.assertEqual(list_strategies(), ["max_pain_call_writing"])

    def test_exact_entry_time_and_full_chain_all_chain_pain(self):
        opportunity = evaluate_snapshot(self.make_frame(), self.metadata)
        self.assertEqual(opportunity.entry_time.hour, 15)
        self.assertEqual(opportunity.entry_time.minute, 0)
        self.assertEqual(opportunity.symbol, "NIFTY")
        self.assertEqual(opportunity.segment, "INDEX_OPTIONS")
        self.assertEqual(opportunity.atm_reference, "spot_fallback")
        self.assertEqual(opportunity.atm_strike, 24000)
        self.assertEqual(opportunity.window_start, 23400)
        self.assertEqual(opportunity.window_end, 24600)
        self.assertEqual(opportunity.max_pain_strike, 24600)
        self.assertEqual(opportunity.max_pain_value, 3400000)
        self.assertEqual(opportunity.target_strike, 25830)
        self.assertEqual(opportunity.sell_strike, 25850)
        self.assertEqual(opportunity.entry_price, 10)
        self.assertEqual(opportunity.lot_size, 65)

    def test_late_entry_is_rejected(self):
        with self.assertRaises(NoOpportunity):
            evaluate_snapshot(self.make_frame(timestamp="2026-04-16T15:00:01+05:30"), self.metadata)

    def test_entry_window_is_three_to_fifteen_calendar_days(self):
        with self.assertRaises(NoOpportunity):
            evaluate_snapshot(self.make_frame(timestamp="2026-04-26T15:00:00+05:30"), self.metadata)
        with self.assertRaises(NoOpportunity):
            evaluate_snapshot(self.make_frame(timestamp="2026-04-12T15:00:00+05:30"), self.metadata)
        evaluate_snapshot(self.make_frame(timestamp="2026-04-25T15:00:00+05:30"), self.metadata)

    def test_official_monthly_metadata_is_mandatory(self):
        with self.assertRaises(ValueError):
            OfficialMetadata(expiry=self.expiry, lot_size=65, listed_strikes=self.strikes, contract_type="weekly")
        with self.assertRaises(ValueError):
            OfficialMetadata(expiry=self.expiry, lot_size=0, listed_strikes=self.strikes)
        with self.assertRaises(ValueError):
            OfficialMetadata(expiry=self.expiry, lot_size=65, listed_strikes=self.strikes, segment="EQUITY")
        with self.assertRaises(ValueError):
            OfficialMetadata(expiry=self.expiry, lot_size=65, listed_strikes=self.strikes, symbol="")

    def test_indian_universe_symbols_and_segments_are_supported(self):
        stock_metadata = self.stock_metadata()
        opportunity = evaluate_snapshot(
            self.make_frame(symbol="RELIANCE", segment="STOCK_OPTIONS"),
            stock_metadata,
        )
        self.assertEqual(opportunity.symbol, "RELIANCE")
        self.assertEqual(opportunity.segment, "STOCK_OPTIONS")
        with self.assertRaises(NoOpportunity):
            evaluate_snapshot(self.make_frame(symbol="RELIANCE", segment="STOCK_OPTIONS"), self.metadata)

    def test_missing_listed_row_or_oi_is_not_treated_as_zero(self):
        frame = self.make_frame()
        frame = frame.drop(frame.index[0])
        with self.assertRaises(NoOpportunity):
            evaluate_snapshot(frame, self.metadata)
        frame = self.make_frame()
        frame.loc[frame["strike"] == 24000, "ce_oi"] = np.nan
        with self.assertRaises(ValueError):
            evaluate_snapshot(frame, self.metadata)

    def test_future_is_preferred_and_spot_is_labelled_fallback(self):
        opportunity = evaluate_snapshot(self.make_frame(future=24100, spot=24000), self.metadata)
        self.assertEqual(opportunity.atm_reference, "future")
        self.assertEqual(opportunity.atm_reference_price, 24100)
        self.assertEqual(opportunity.atm_strike, 24100)
        fallback = evaluate_snapshot(self.make_frame(future=None, spot=24000), self.metadata)
        self.assertEqual(fallback.atm_reference, "spot_fallback")

    def test_lower_strike_wins_a_pain_tie(self):
        frame = self.make_frame()
        frame["ce_oi"] = 0
        frame["pe_oi"] = 0
        result = calculate_max_pain(frame, 24000, reference_name="spot_fallback")
        self.assertEqual(result.max_pain_strike, result.window_start)

    def test_missing_entry_bid_skips_opportunity(self):
        frame = self.make_frame()
        frame.loc[frame["strike"] == 25850, "ce_bid"] = np.nan
        with self.assertRaises(NoOpportunity):
            evaluate_snapshot(frame, self.metadata)

    def test_exit_must_be_strictly_after_1515_and_quote_must_exist(self):
        entry_frame = self.make_frame()
        result = backtest(
            [entry_frame],
            [self.make_exit("2026-04-28T15:15:00+05:30")],
            self.metadata,
            daily_only=False,
        )
        self.assertEqual(len(result.trades), 0)
        self.assertEqual(len(result.unclosed), 1)

        result = backtest(
            [entry_frame],
            [self.make_exit("2026-04-28T15:16:00+05:30")],
            self.metadata,
            daily_only=False,
        )
        self.assertEqual(len(result.trades), 1)
        self.assertEqual(len(result.unclosed), 0)
        trade = result.trades[0]
        self.assertAlmostEqual(trade.gross_pnl, (10 - 0.05) * 65)
        self.assertAlmostEqual(trade.net_pnl, trade.gross_pnl - trade.charges)
        self.assertGreater(trade.charges, 0)
        self.assertEqual(result.summary()["total_trades"], 1)

    def test_daily_scan_ranks_best_credit_and_deduplicates_day(self):
        result = scan_snapshots([self.make_frame(bid=10), self.make_frame(bid=12)], self.metadata)
        self.assertEqual(len(result.opportunities), 2)
        self.assertGreater(result.opportunities[0].net_entry_credit, result.opportunities[1].net_entry_credit)
        daily = best_daily_opportunities(result.opportunities)
        self.assertEqual(len(daily), 1)
        self.assertEqual(daily[0].entry_price, 12)
        self.assertEqual(len(best_daily_by_symbol(result.opportunities)), 1)

    def test_combined_file_scans_each_snapshot_and_isolates_rejections(self):
        valid = self.make_frame()
        late = self.make_frame(timestamp="2026-04-16T15:00:01+05:30")
        result = scan_snapshots([pd.concat([valid, late], ignore_index=True)], self.metadata)
        self.assertEqual(len(result.opportunities), 1)
        self.assertEqual(len(result.rejected), 1)
        self.assertIn("entry must be exactly 15:00:00 IST", result.rejected[0]["reason"])

    def test_load_chain_csv_recurses_nested_universe_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nested = root / "stocks" / "monthly"
            nested.mkdir(parents=True)
            self.make_frame().to_csv(root / "index.csv", index=False)
            self.make_frame(symbol="RELIANCE", segment="STOCK_OPTIONS").to_csv(nested / "stock.CSV", index=False)
            frames = load_chain_csv(root)
            self.assertEqual(len(frames), 2)

    def test_same_expiry_different_symbols_do_not_collide(self):
        stock_metadata = self.stock_metadata()
        nifty_frame = self.make_frame(bid=10)
        stock_frame = self.make_frame(bid=12, symbol="RELIANCE", segment="STOCK_OPTIONS")
        result = scan_snapshots([nifty_frame, stock_frame], [self.metadata, stock_metadata])
        self.assertEqual(len(result.opportunities), 2)
        self.assertEqual({item.symbol for item in result.opportunities}, {"NIFTY", "RELIANCE"})
        self.assertEqual(len(best_daily_opportunities(result.opportunities)), 1)
        self.assertEqual(len(best_daily_by_symbol(result.opportunities)), 2)

        exits = [
            self.make_exit("2026-04-28T15:16:00+05:30", ask=0.05, symbol="NIFTY"),
            self.make_exit(
                "2026-04-28T15:16:00+05:30",
                ask=0.10,
                symbol="RELIANCE",
                segment="STOCK_OPTIONS",
            ),
        ]
        backtest_result = backtest(
            [nifty_frame, stock_frame],
            exits,
            [self.metadata, stock_metadata],
            daily_only=False,
        )
        self.assertEqual(len(backtest_result.trades), 2)
        exit_by_symbol = {trade.opportunity.symbol: trade.exit_price for trade in backtest_result.trades}
        self.assertEqual(exit_by_symbol, {"NIFTY": 0.05, "RELIANCE": 0.10})


class TestMetadataBuilder(unittest.TestCase):
    def write_calendar(self, path, rows):
        pd.DataFrame(rows).to_csv(path, index=False)

    def write_bhavcopy(self, path, rows):
        fields = ["FinInstrmTp", "TckrSymb", "XpryDt", "OptnTp", "StrkPric", "NewBrdLotQty"]
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("bhavcopy.csv", buffer.getvalue())

    def contract(self, symbol, expiry, option_type, strike, lot, instrument):
        return {
            "FinInstrmTp": instrument,
            "TckrSymb": symbol,
            "XpryDt": expiry,
            "OptnTp": option_type,
            "StrkPric": strike,
            "NewBrdLotQty": lot,
        }

    def test_builds_only_complete_monthly_candidates_and_rejects_candidate_status(self):
        with tempfile.TemporaryDirectory() as directory:
            calendar = Path(directory) / "calendar.csv"
            bhavcopy = Path(directory) / "bhavcopy.zip"
            output = Path(directory) / "candidate.csv"
            self.write_calendar(calendar, [
                {"expiry_date": "2027-01-25", "underlying": "NIFTY", "segment": "index", "expiry_type": "monthly", "status": "listed"},
                {"expiry_date": "2027-01-05", "underlying": "NIFTY", "segment": "index", "expiry_type": "weekly", "status": "listed"},
                {"expiry_date": "2027-01-25", "underlying": "STOCKS", "segment": "stock", "expiry_type": "monthly", "status": "listed"},
            ])
            rows = []
            for strike in (24000, 24050):
                for option_type in ("CE", "PE"):
                    rows.append(self.contract("NIFTY", "2027-01-25", option_type, strike, 65, "IDO"))
                    rows.append(self.contract("NIFTY", "2027-02-23", option_type, strike, 65, "IDO"))
            for option_type in ("CE", "PE"):
                rows.append(self.contract("NIFTY", "2027-01-05", option_type, 24000, 65, "IDO"))
                rows.append(self.contract("RELIANCE", "2027-01-25", option_type, 2500, 500, "STO"))
            self.write_bhavcopy(bhavcopy, rows)
            result = build_metadata_candidates(bhavcopy, [calendar])
            self.assertEqual({row["symbol"] for row in result.rows}, {"NIFTY", "RELIANCE"})
            self.assertEqual(result.skipped_weekly, 1)
            self.assertEqual(len(result.rejected), 1)
            self.assertEqual(result.rows[0]["verification_status"], "candidate")
            write_metadata_candidates(result, output)
            with self.assertRaises(ValueError):
                load_metadata_csv(output)

    def test_rejects_incomplete_chain_and_computed_calendar_date(self):
        with tempfile.TemporaryDirectory() as directory:
            calendar = Path(directory) / "calendar.csv"
            bhavcopy = Path(directory) / "bhavcopy.zip"
            self.write_calendar(calendar, [
                {"expiry_date": "2027-01-25", "underlying": "NIFTY", "segment": "index", "expiry_type": "monthly", "status": "computed"},
            ])
            self.write_bhavcopy(bhavcopy, [self.contract("NIFTY", "2027-01-25", "CE", 24000, 65, "IDO")])
            result = build_metadata_candidates(bhavcopy, [calendar])
            self.assertEqual(result.rows, [])
            self.assertEqual(result.rejected[0]["reason"], "calendar date is computed, not listed")

            self.write_calendar(calendar, [
                {"expiry_date": "2027-01-25", "underlying": "NIFTY", "segment": "index", "expiry_type": "monthly", "status": "listed"},
            ])
            result = build_metadata_candidates(bhavcopy, [calendar])
            self.assertEqual(result.rows, [])
            self.assertEqual(result.rejected[0]["reason"], "listed chain is not complete two-sided CE/PE")


class TestUnverifiedHellomohan(unittest.TestCase):
    def make_payload(self, pe_oi="1,000"):
        return {
            "TESTSTOCK": {
                "expiryDate": "27JAN2022",
                "symbol": "TESTSTOCK",
                "stPrice": {"lastPrice": "2000.00"},
                "lotSize": 250,
                "asOn": "14-JAN-2022 16:00:00 Hours IST",
                "optionChain": [
                    {
                        "strikePrice": "24000.00",
                        "ciOpenInterest": "1,000",
                        "poOpenInterest": pe_oi,
                        "ciBidPrice": "10.50",
                        "ciOfferPrice": "11.00",
                        "ciLTP": "10.75",
                        "poBidPrice": "8.00",
                        "poOfferPrice": "8.50",
                        "poLTP": "8.20",
                    },
                    {
                        "strikePrice": "24050.00",
                        "ciOpenInterest": "2,000",
                        "poOpenInterest": "3,000",
                        "ciBidPrice": "11.00",
                        "ciOfferPrice": "11.50",
                        "ciLTP": "11.25",
                        "poBidPrice": "9.00",
                        "poOfferPrice": "9.50",
                        "poLTP": "9.25",
                    },
                ],
            }
        }

    def write_payload(self, directory, payload):
        path = Path(directory) / "chain.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_parser_preserves_unverified_provenance_and_missing_oi(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_payload(directory, self.make_payload(pe_oi="-"))
            result = load_hellomohan_frames(path, segment="STOCK_OPTIONS")
        self.assertEqual(len(result.frames), 1)
        frame = result.frames[0]
        self.assertEqual(frame.loc[0, "timestamp"], "2022-01-14T16:00:00+05:30")
        self.assertEqual(frame.loc[0, "expiry"], "2022-01-27")
        self.assertEqual(frame.loc[0, "symbol"], "TESTSTOCK")
        self.assertEqual(frame.loc[0, "segment"], "STOCK_OPTIONS")
        self.assertEqual(frame.loc[0, "lot_size"], 250)
        self.assertEqual(frame.loc[0, "ce_oi"], 1000)
        self.assertTrue(np.isnan(frame.loc[0, "pe_oi"]))
        self.assertEqual(frame.loc[0, "ce_bid"], 10.5)
        self.assertEqual(frame.loc[0, "ce_ask"], 11.0)
        self.assertFalse(result.provenance["official_metadata"])
        self.assertEqual(result.provenance["verification_status"], "unverified")

    def test_strict_strategy_rejects_non_1500_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_payload(directory, self.make_payload())
            result = load_hellomohan_frames(path, segment="STOCK_OPTIONS")
        metadata = OfficialMetadata(
            expiry=date(2022, 1, 27),
            lot_size=250,
            listed_strikes=(24000, 24050),
            symbol="TESTSTOCK",
            segment="STOCK_OPTIONS",
        )
        frame = result.frames[0].drop(columns=["verification_status"])
        with self.assertRaisesRegex(NoOpportunity, "exactly 15:00:00 IST"):
            evaluate_snapshot(frame, metadata)


class TestUnverifiedSenthilKaggle(unittest.TestCase):
    def write_csv(self, directory):
        path = Path(directory) / "NIFTY-30MAY24-21MAY24.csv"
        rows = []
        for strike in (20000, 20050, 21000):
            for option_type in ("CE", "PE"):
                rows.append({
                    "datetime": "15:00",
                    "strike_price": strike,
                    "right": option_type,
                    "open": 10,
                    "high": 10,
                    "low": 10,
                    "close": 10,
                    "open_interest": 0,
                    "volume": 0,
                })
        pd.DataFrame(rows).to_csv(path, index=False)
        return path

    def test_parser_preserves_unverified_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            result = load_senthil_kaggle_frames(self.write_csv(directory))
        self.assertEqual(len(result.frames), 1)
        self.assertEqual(result.rejected, [])
        frame = result.frames[0]
        self.assertEqual(frame["timestamp"].unique().tolist(), ["2024-05-21T15:00:00+05:30"])
        self.assertEqual(frame["expiry"].unique().tolist(), ["2024-05-30"])
        self.assertEqual(frame["symbol"].unique().tolist(), ["NIFTY"])
        self.assertEqual(frame["segment"].unique().tolist(), ["INDEX_OPTIONS"])
        self.assertEqual(frame["verification_status"].unique().tolist(), ["unverified"])
        self.assertTrue(frame[["ce_oi", "pe_oi"]].notna().all().all())
        self.assertTrue(frame["ce_last"].eq(10).all())
        self.assertTrue(frame["lot_size"].isna().all())
        self.assertTrue(frame["spot"].isna().all())
        self.assertFalse(result.provenance["official_metadata"])
        self.assertEqual(result.provenance["verification_status"], "unverified")

    def test_strict_strategy_rejects_unverified_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            result = load_senthil_kaggle_frames(self.write_csv(directory))
        frame = result.frames[0].copy()
        frame["spot"] = 20000.0
        frame["lot_size"] = 25
        frame.loc[frame["strike"] == 21000, "ce_bid"] = 10.0
        metadata = OfficialMetadata(
            expiry=date(2024, 5, 30),
            lot_size=25,
            listed_strikes=(20000, 20050, 21000),
            symbol="NIFTY",
            segment="INDEX_OPTIONS",
        )
        with self.assertRaisesRegex(NoOpportunity, "provenance"):
            evaluate_snapshot(frame, metadata)
        opportunity = evaluate_snapshot(frame.drop(columns=["verification_status"]), metadata)
        self.assertEqual(opportunity.sell_strike, 21000)


class TestUnverifiedSessionLogs(unittest.TestCase):
    def write_gzip(self, directory):
        path = Path(directory) / "ticks.jsonl.gz"
        rows = []
        for timestamp in ("2026-10-22 15:00:02.472", "2026-10-22 15:00:06.214"):
            rows.append({
                "timestamp": timestamp,
                "spot": {"ltp": 22650.1},
                "future": {
                    "ltp": 22695.8,
                    "contract_info": {"expiry": "2026-10-27", "lot_size": 65},
                },
                "option_chain": [
                    {
                        "strike": 22700.0,
                        "expiry": "2026-10-27",
                        "call": {"oi": 0, "bid": 1.0, "ask": 1.2, "ltp": 1.1},
                        "put": {"oi": 0, "bid": 1.0, "ask": 1.2, "ltp": 1.1},
                    },
                    {
                        "strike": 24000.0,
                        "expiry": "2026-10-27",
                        "call": {"oi": 0, "bid": 10.0, "ask": 10.2, "ltp": 10.1},
                        "put": {"oi": 0, "bid": 1.0, "ask": 1.2, "ltp": 1.1},
                    },
                ],
            })
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row) + "\n")
        return path

    def test_parser_preserves_exact_timestamps_and_unverified_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            result = load_session_log_frames(self.write_gzip(directory))
        self.assertEqual(len(result.frames), 1)
        self.assertEqual(result.rejected, [])
        frame = result.frames[0]
        self.assertEqual(len(frame), 4)
        self.assertEqual(frame["timestamp"].iloc[0], "2026-10-22T15:00:02.472000+05:30")
        self.assertEqual(frame["expiry"].unique().tolist(), ["2026-10-27"])
        self.assertEqual(frame["symbol"].unique().tolist(), ["NIFTY"])
        self.assertEqual(frame["segment"].unique().tolist(), ["INDEX_OPTIONS"])
        self.assertTrue(frame["lot_size"].eq(65).all())
        self.assertTrue(frame["spot"].eq(22650.1).all())
        self.assertTrue(frame["future"].eq(22695.8).all())
        self.assertEqual(frame["verification_status"].unique().tolist(), ["unverified"])
        self.assertTrue(frame[["ce_oi", "pe_oi"]].notna().all().all())
        self.assertTrue(frame.loc[frame["strike"] == 24000, "ce_bid"].eq(10).all())
        self.assertFalse(result.provenance["official_metadata"])
        self.assertEqual(result.provenance["verification_status"], "unverified")

    def test_strict_strategy_rejects_unverified_session_log_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            result = load_session_log_frames(self.write_gzip(directory))
        frame = result.frames[0].iloc[:2].copy()
        frame["timestamp"] = "2026-10-22T15:00:00+05:30"
        metadata = OfficialMetadata(
            expiry=date(2026, 10, 27),
            lot_size=65,
            listed_strikes=(22700, 24000),
            symbol="NIFTY",
            segment="INDEX_OPTIONS",
        )
        with self.assertRaisesRegex(NoOpportunity, "provenance"):
            evaluate_snapshot(frame, metadata)
        opportunity = evaluate_snapshot(frame.drop(columns=["verification_status"]), metadata)
        self.assertEqual(opportunity.sell_strike, 24000)


class TestUniverseCli(unittest.TestCase):
    def test_live_universe_iterates_every_metadata_row(self):
        import main as cli

        class FakeChain:
            def __init__(self, symbol, expiry):
                self.symbol = symbol
                self.expiry_date = expiry
                self.timestamp = "2026-04-16T15:00:00+05:30"
                self.underlying_price = 24000
                self.strikes = [{"strike": 24000}]

            def to_dataframe(self):
                return pd.DataFrame([{"strike": 24000, "ce_oi": 1, "pe_oi": 1}])

        class FakeSource:
            def __init__(self):
                self.calls = []

            def get_option_chain(self, symbol, expiry_date=None):
                self.calls.append((symbol, expiry_date))
                return FakeChain(symbol, expiry_date)

        metadata = {
            ("NIFTY", date(2026, 4, 28)): OfficialMetadata(
                expiry=date(2026, 4, 28), lot_size=65, listed_strikes=(24000,), symbol="NIFTY"
            ),
            ("RELIANCE", date(2026, 4, 28)): OfficialMetadata(
                expiry=date(2026, 4, 28),
                lot_size=250,
                listed_strikes=(24000,),
                symbol="RELIANCE",
                segment="STOCK_OPTIONS",
            ),
        }
        source = FakeSource()
        with patch.object(cli.DataSourceFactory, "create", return_value=source):
            frames, rejected = cli._live_universe_frames(
                SimpleNamespace(source="fake", symbol=None), metadata
            )
        self.assertEqual(len(frames), 2)
        self.assertEqual(rejected, [])
        self.assertEqual({frame["symbol"].iloc[0] for frame in frames}, {"NIFTY", "RELIANCE"})
        self.assertEqual({call[0] for call in source.calls}, {"NIFTY", "RELIANCE"})


class TestRetainedInfrastructure(unittest.TestCase):
    def test_cost_model_uses_one_whole_lot_quantity(self):
        model = IndianCostModel(product=ProductType.NRML)
        cost = model.calculate(Segment.INDEX_OPTIONS, "sell", 10, quantity=65)
        self.assertGreater(cost.total, 0)
        self.assertEqual(cost.stt, 0.00625 * 10 * 65)

    def test_generic_modules_remain_importable(self):
        from advanced_analytics import compare_to_benchmark, monte_carlo_test
        from analytics import analyze_option_chain
        from data_sources.factory import DataSourceFactory
        from enhanced_metrics import calc_metrics
        from paper_trading import PaperBroker
        from regime import detect_regimes
        from risk_xray import compute_risk_xray

        self.assertTrue(callable(compare_to_benchmark))
        self.assertTrue(callable(monte_carlo_test))
        self.assertTrue(callable(analyze_option_chain))
        self.assertTrue(hasattr(DataSourceFactory, "list_available"))
        self.assertTrue(callable(calc_metrics))
        self.assertTrue(callable(PaperBroker))
        self.assertTrue(callable(detect_regimes))
        self.assertTrue(callable(compute_risk_xray))

    def test_order_book_parsing_and_summary_remain_available(self):
        from order_book import OrderBook

        quote = {
            "orderBook": {
                "buyPrice1": 764.75,
                "buyQuantity1": 459,
                "sellPrice1": 764.90,
                "sellQuantity1": 266,
                "lastPrice": 764.90,
            }
        }
        book = OrderBook.from_nse_quote("TEST", quote)
        self.assertEqual(book.best_bid.price, 764.75)
        self.assertEqual(book.best_ask.price, 764.90)
        self.assertIn(book.summary()["signal"], {"bullish", "bearish", "neutral", "wide_spread_avoid"})


if __name__ == "__main__":
    unittest.main()

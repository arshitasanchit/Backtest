import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from backtest_prep.adapters import (
    HttpJsonDataAdapter,
    HttpNseJsonDataAdapter,
    OpenChartDownloader,
    PluginUnavailableError,
    SnapshotBatch,
    create_data_adapter,
)
from backtest_prep.cli import main
from backtest_prep.engine import Engine, load_config, plugin_status
from backtest_prep.models import ChainSnapshot, Quote
from backtest_prep.nse_snapshot import write_snapshot_csv


def make_quote(strike, option_type, mid, timestamp, expiry, oi=100):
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


def paper_snapshots():
    entry_time = "2026-01-15 15:00:00"
    expiry = "2026-01-29"
    quotes = []
    for strike, call_oi, put_oi in [(23900, 100, 1000), (24000, 1000, 100), (24100, 100, 100)]:
        quotes.append(make_quote(strike, "CE", 100, entry_time, expiry, call_oi))
        quotes.append(make_quote(strike, "PE", 100, entry_time, expiry, put_oi))
    quotes.append(make_quote(25200, "CE", 20, entry_time, expiry, 0))
    entry = ChainSnapshot(entry_time, "NIFTY", expiry, 23000, tuple(quotes), forward=24000)
    exit_time = "2026-01-29 15:15:00"
    exit_snapshot = ChainSnapshot(
        exit_time,
        "NIFTY",
        expiry,
        23000,
        (make_quote(25200, "CE", 5, exit_time, expiry, 0),),
    )
    return entry, exit_snapshot


def normalized_payload():
    return {
        "snapshots": [
            {
                "timestamp": "2026-01-15 15:00:00",
                "underlying": "NIFTY",
                "expiry": "2026-01-29",
                "spot": 23000,
                "forward": 24000,
                "quotes": [
                    {
                        "strike": 25200,
                        "option_type": "CE",
                        "bid": 19,
                        "ask": 21,
                        "last": 20,
                        "oi": 0,
                        "volume": 10,
                    }
                ],
            }
        ]
    }


def raw_nse_payload():
    return {
        "data": [
            {
                "strike": 24000,
                "expiry": "29-Jan-2026",
                "callBid": 90,
                "callAsk": 110,
                "callLast": 100,
                "callOI": 1000.5,
                "callVolume": 500,
                "callIV": 25.5,
                "callUnderlying": 24000,
                "putBid": 80,
                "putAsk": 100,
                "putLast": 90,
                "putOI": 2000,
                "putVolume": 600,
                "putIV": 26.5,
                "putUnderlying": 24000,
            }
        ]
    }


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class FakeFrame:
    def to_csv(self, path, index=False):
        Path(path).write_text("symbol\nNIFTY\n", encoding="utf-8")

    def __len__(self):
        return 2


class StaticAdapter:
    def __init__(self, snapshots):
        self.snapshots = snapshots

    def load(self, config):
        return self.snapshots


class EngineTests(unittest.TestCase):
    def test_csv_adapter_runs_existing_paper_bot(self):
        with tempfile.TemporaryDirectory() as directory:
            entry_path = Path(directory) / "entry.csv"
            exit_path = Path(directory) / "exit.csv"
            entry, exit_snapshot = paper_snapshots()
            write_snapshot_csv(entry, entry_path)
            write_snapshot_csv(exit_snapshot, exit_path)
            result = Engine().run(
                {
                    "mode": "paper",
                    "strategy": "max_pain_call_writing",
                    "data": {"type": "csv", "paths": [str(entry_path), str(exit_path)]},
                    "lot_size": 65,
                    "official_expiries": ["2026-01-29"],
                    "initial_cash": 100000,
                    "costs_per_order": 20,
                    "margin_per_lot": 1000,
                }
            )
        self.assertEqual(result["mode"], "paper_only")
        self.assertEqual(len(result["closed_trades"]), 1)
        self.assertEqual(result["closed_trades"][0]["net_pnl"], 935)
        self.assertEqual(result["cash_balance"], 100935)

    def test_nse_json_adapter_normalizes_snapshot(self):
        row = {
            "strike": 24000,
            "expiry": "29-Jan-2026",
            "callBid": 90,
            "callAsk": 110,
            "callLast": 100,
            "callOI": 1000.5,
            "callVolume": 500,
            "callIV": 25.5,
            "callUnderlying": 24000,
            "putBid": 80,
            "putAsk": 100,
            "putLast": 90,
            "putOI": 2000,
            "putVolume": 600,
            "putIV": 26.5,
            "putUnderlying": 24000,
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chain.json"
            path.write_text(json.dumps({"data": [row]}), encoding="utf-8")
            snapshots = Engine()._load_snapshots(
                {
                    "type": "nse_json",
                    "path": str(path),
                    "timestamp": "2026-01-15T15:00",
                    "forward": 24100,
                }
            )
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0].timestamp, "2026-01-15 15:00:00")
        self.assertEqual(snapshots[0].expiry, "2026-01-29")
        self.assertEqual(snapshots[0].quotes[0].oi, 1000.5)

    def test_http_adapter_uses_environment_key_and_normalized_json(self):
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["timeout"] = timeout
            captured["headers"] = {key.lower(): value for key, value in request.header_items()}
            return FakeResponse(normalized_payload())

        with patch.dict(os.environ, {"BACKTEST_TEST_API_KEY": "unit-test-value"}):
            snapshots = HttpJsonDataAdapter(opener=opener).load(
                {
                    "url": "https://example.invalid/snapshots",
                    "api_key_env": "BACKTEST_TEST_API_KEY",
                    "timeout": 7,
                }
            )
        self.assertEqual(captured["url"], "https://example.invalid/snapshots")
        self.assertEqual(captured["timeout"], 7)
        self.assertEqual(captured["headers"]["x-api-key"], "unit-test-value")
        self.assertEqual(snapshots[0].spot, 23000)
        self.assertEqual(snapshots[0].quotes[0].mid, 20)

    def test_http_adapter_requires_environment_key(self):
        def opener(request, timeout):
            raise AssertionError("network opener must not be called")

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(PluginUnavailableError):
                HttpJsonDataAdapter(opener=opener).load(
                    {"url": "https://example.invalid/snapshots", "api_key_env": "MISSING_TEST_KEY"}
                )

    def test_openchart_downloader_uses_injected_client(self):
        captured = {}

        class Client:
            def historical(self, symbol, segment, start, end, interval):
                captured.update(
                    symbol=symbol,
                    segment=segment,
                    start=start,
                    end=end,
                    interval=interval,
                )
                return FakeFrame()

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "ohlcv.csv"
            result = OpenChartDownloader(client_factory=Client).download(
                {
                    "symbol": "NIFTY",
                    "segment": "IDX",
                    "start": "2026-01-01",
                    "end": "2026-01-31",
                    "interval": "1d",
                    "output": str(output),
                }
            )
            self.assertTrue(output.exists())
        self.assertEqual(captured["symbol"], "NIFTY")
        self.assertEqual(captured["start"], datetime(2026, 1, 1))
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["mode"], "openchart_download")

    def test_local_json_adapter_loads_normalized_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshots.json"
            path.write_text(json.dumps(normalized_payload()), encoding="utf-8")
            snapshots = Engine()._load_snapshots({"type": "json", "path": str(path)})
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0].quotes[0].strike, 25200)

    def test_http_nse_adapter_uses_get_and_nse_normalizer(self):
        captured = {}

        def opener(request, timeout):
            captured["method"] = request.get_method()
            return FakeResponse(raw_nse_payload())

        snapshots = HttpNseJsonDataAdapter(opener=opener).load(
            {
                "url": "https://example.invalid/nse-option-chain",
                "timestamp": "2026-01-15 15:00:00",
                "forward": 24100,
            }
        )
        self.assertEqual(captured["method"], "GET")
        self.assertEqual(snapshots[0].expiry, "2026-01-29")
        self.assertEqual(snapshots[0].quotes[0].oi, 1000.5)

    def test_paper_engine_loads_official_contract_metadata(self):
        contract = {
            "entry_date": "2026-01-15",
            "expiry": "2026-01-29",
            "lot_size": 65,
            "source": "NSE F&O UDiFF official contract metadata",
        }
        engine = Engine(adapters={"csv": StaticAdapter(paper_snapshots())})
        with patch("backtest_prep.engine.load_official_contract", return_value=contract) as loader:
            result = engine.run(
                {
                    "mode": "paper",
                    "data": {"type": "csv"},
                    "contract": {
                        "type": "nse_udiff",
                        "directory": "official-udiff",
                        "entry_date": "2026-01-15",
                    },
                }
            )
        loader.assert_called_once_with(
            "official-udiff", "2026-01-15", max_days=15, expiry=None
        )
        self.assertEqual(result["official_contract"], contract)
        self.assertEqual(result["closed_trades"][0]["net_pnl"], 935)

    def test_data_source_list_runs_bounded_paper_replay(self):
        entry, exit_snapshot = paper_snapshots()
        batches = {
            "entry": SnapshotBatch([entry], paper_eligible=True, granularity="intraday"),
            "exit": SnapshotBatch([exit_snapshot], paper_eligible=True, granularity="intraday"),
        }

        class Adapter:
            def load(self, config):
                return batches[config["name"]]

        result = Engine(adapters={"openalgo": Adapter()}).run(
            {
                "mode": "paper",
                "data": [
                    {"type": "openalgo", "name": "entry"},
                    {"type": "openalgo", "name": "exit"},
                ],
                "lot_size": 65,
                "official_expiries": ["2026-01-29"],
                "initial_cash": 100000,
                "costs_per_order": 20,
                "margin_per_lot": 1000,
            }
        )
        self.assertEqual(len(result["closed_trades"]), 1)
        self.assertEqual(result["closed_trades"][0]["net_pnl"], 935)

    def test_research_dispatch_uses_existing_research_runner(self):
        with patch("backtest_prep.engine.run_research_backtests", return_value={"ok": True}) as runner:
            result = Engine().run(
                {"mode": "research", "data": {"type": "chiraga", "path": "input.parquet"}}
            )
        self.assertEqual(result, {"ok": True})
        self.assertEqual(runner.call_args.args[0], ["input.parquet"])

    def test_market_scan_dispatch_accepts_inline_candidates(self):
        candidate = {
            "underlying": "NIFTY",
            "expiry": "2026-01-29",
            "strike": 24000,
            "option_type": "CE",
            "side": "buy",
            "premium": 10,
            "lot_size": 65,
            "volume": 100,
            "oi": 1000,
            "bid": 9,
            "ask": 11,
            "gross_pnl": 120,
            "costs": 20,
            "max_drawdown": 5,
        }
        result = Engine().run(
            {
                "mode": "market_scan",
                "data": {"type": "json", "candidates": [candidate]},
                "filters": {"require_quotes": True, "min_volume": 50},
            }
        )
        self.assertEqual(len(result["ranking"]), 1)
        self.assertEqual(result["ranking"][0]["rank"], 1)

    def test_plugin_status_does_not_claim_external_engines(self):
        plugins = {plugin["name"]: plugin for plugin in plugin_status()}
        for name in ("backtrader", "nautilus_trader", "freqtrade", "turing_trader"):
            self.assertFalse(plugins[name]["available"])
            self.assertIn("not bundled", plugins[name]["detail"])
        self.assertTrue(plugins["csv"]["available"])
        self.assertTrue(plugins["json"]["available"])
        self.assertTrue(plugins["nse_http"]["available"])
        self.assertTrue(plugins["nse_udiff"]["available"])
        self.assertTrue(plugins["nse_udiff_download"]["available"])
        self.assertTrue(plugins["nse_membership"]["available"])
        self.assertTrue(plugins["http_json"]["available"])

    def test_invalid_mode_strategy_and_adapter_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown engine mode"):
            Engine().run({"mode": "unknown"})
        with self.assertRaisesRegex(ValueError, "only max_pain_call_writing"):
            Engine().run({"mode": "paper", "strategy": "jade_lizard"})
        with self.assertRaisesRegex(ValueError, "unknown data adapter"):
            Engine()._load_snapshots({"type": "unknown"})
        with self.assertRaisesRegex(ValueError, "unknown data adapter"):
            create_data_adapter("unknown")

    def test_load_config_requires_json_object(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON object"):
                load_config(path)

    def test_engine_plugins_cli(self):
        output = io.StringIO()
        with redirect_stdout(output):
            main(["engine", "plugins"])
        payload = json.loads(output.getvalue())
        self.assertIn("plugins", payload)


if __name__ == "__main__":
    unittest.main()

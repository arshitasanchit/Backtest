import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backtest_prep.adapters import PluginUnavailableError
from backtest_prep.engine import Engine
from backtest_prep.external_adapters import NseDbDataAdapter, OpenAlgoDataAdapter


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def nse_db_live_payload():
    return {
        "symbol": "NIFTY",
        "expiry": "2026-01-29",
        "underlying_last_price": 23000,
        "provider": "nse",
        "nse_option_chain_timestamp": "15-Jan-2026 15:00:00",
        "strikes": [
            {
                "strike": 24000,
                "ce": {
                    "last_price": 100,
                    "top_bid_price": 90,
                    "top_ask_price": 110,
                    "oi": 1000,
                    "volume": 500,
                    "implied_volatility": 0.25,
                    "delta": 0.5,
                },
                "pe": {
                    "last_price": 90,
                    "top_bid_price": 80,
                    "top_ask_price": 100,
                    "oi": 2000,
                    "volume": 600,
                    "implied_volatility": 0.26,
                    "delta": -0.5,
                },
            },
            {
                "strike": 25200,
                "ce": {
                    "last_price": 0,
                    "top_bid_price": 0,
                    "top_ask_price": 0,
                    "oi": 0,
                    "volume": 0,
                },
                "pe": None,
            },
        ],
    }


def nse_db_history_payload():
    return {
        "symbol": "NIFTY",
        "trade_date": "2026-01-15",
        "expiry_date": "2026-01-29",
        "underlying_close": 23000,
        "strikes": [
            {
                "strike_price": 24000,
                "ce_iv": 0.25,
                "pe_iv": 0.26,
                "ce_delta": 0.5,
                "pe_delta": -0.5,
                "ce_oi": 1000,
                "pe_oi": 2000,
                "ce_ltp": 100,
                "pe_ltp": 90,
                "ce_volume": 500,
                "pe_volume": 600,
            }
        ],
    }


def openalgo_payload():
    return {
        "status": "success",
        "underlying": "NIFTY",
        "underlying_ltp": 23000,
        "expiry_date": "29JAN26",
        "forward_price": 24100,
        "chain": [
            {
                "strike": 24000,
                "ce": {
                    "ltp": 100,
                    "bid": 90,
                    "ask": 110,
                    "volume": 500,
                    "oi": 1000,
                    "implied_volatility": 25.0,
                    "delta": 0.5,
                    "lotsize": 65,
                },
                "pe": {
                    "ltp": 90,
                    "bid": 80,
                    "ask": 100,
                    "volume": 600,
                    "oi": 2000,
                    "implied_volatility": 26.0,
                    "delta": -0.5,
                    "lotsize": 65,
                },
            },
            {
                "strike": 25200,
                "ce": {"ltp": 0, "bid": 0, "ask": 0, "volume": 0, "oi": 0},
                "pe": None,
            },
        ],
    }


class ExternalAdapterTests(unittest.TestCase):
    def test_nse_db_live_normalizes_chain_timestamp_and_iv(self):
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            return FakeResponse(nse_db_live_payload())

        batch = NseDbDataAdapter(opener=opener).load({"symbol": "NIFTY"})
        snapshot = batch[0]
        self.assertEqual(captured["url"], "http://127.0.0.1:8001/api/live/NIFTY/option-chain")
        self.assertEqual(snapshot.timestamp, "2026-01-15 15:00:00")
        self.assertEqual(snapshot.expiry, "2026-01-29")
        self.assertEqual(snapshot.spot, 23000)
        self.assertEqual(len(snapshot.quotes), 2)
        call = next(quote for quote in snapshot.quotes if quote.option_type == "CE")
        self.assertEqual(call.iv, 25.0)
        self.assertEqual(call.oi, 1000)
        self.assertTrue(batch.metadata["paper_eligible"])
        self.assertFalse(batch.metadata["timestamp_synchronization_proven"])

    def test_nse_db_history_exports_eod_but_is_not_paper_eligible(self):
        def opener(request, timeout):
            return FakeResponse(nse_db_history_payload())

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "history.json"
            engine = Engine(adapters={"nse_db": NseDbDataAdapter(opener=opener)})
            result = engine.run(
                {
                    "mode": "export_snapshots",
                    "data": {
                        "type": "nse_db",
                        "kind": "history",
                        "symbol": "NIFTY",
                        "trade_date": "2026-01-15",
                    },
                    "output": str(output),
                }
            )
            payload = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(result["metadata"]["granularity"], "eod")
        self.assertFalse(result["metadata"]["paper_eligible"])
        self.assertEqual(payload["metadata"]["granularity"], "eod")
        self.assertEqual(payload["snapshots"][0]["timestamp"], "2026-01-15 15:30:00")
        self.assertEqual(payload["snapshots"][0]["quotes"][0]["iv"], 25.0)

        with self.assertRaisesRegex(ValueError, "EOD history"):
            Engine(adapters={"nse_db": NseDbDataAdapter(opener=opener)}).run(
                {
                    "mode": "paper",
                    "data": {
                        "type": "nse_db",
                        "kind": "history",
                        "symbol": "NIFTY",
                        "trade_date": "2026-01-15",
                    },
                }
            )

    def test_openalgo_live_uses_env_key_and_ignores_provider_forward(self):
        captured = {}

        def opener(request, timeout):
            captured["method"] = request.get_method()
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse(openalgo_payload())

        with patch.dict(os.environ, {"BACKTEST_OPENALGO_TEST_KEY": "unit-test-key"}):
            batch = OpenAlgoDataAdapter(opener=opener).load(
                {
                    "api_key_env": "BACKTEST_OPENALGO_TEST_KEY",
                    "timestamp": "2026-01-15 15:00:00",
                    "expiry": "2026-01-29",
                }
            )
        snapshot = batch[0]
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["url"], "http://127.0.0.1:5000/api/v1/optionchain")
        self.assertEqual(captured["body"]["expiry_date"], "29JAN26")
        self.assertEqual(captured["body"]["apikey"], "unit-test-key")
        self.assertIsNone(snapshot.forward)
        self.assertEqual(snapshot.quotes[0].iv, 25.0)
        self.assertTrue(batch.metadata["provider_forward_ignored"])
        self.assertTrue(batch.metadata["paper_eligible"])

    def test_openalgo_requires_environment_key_and_loopback_url(self):
        def opener(request, timeout):
            raise AssertionError("opener must not be called")

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(PluginUnavailableError):
                OpenAlgoDataAdapter(opener=opener).load(
                    {
                        "api_key_env": "MISSING_OPENALGO_KEY",
                        "timestamp": "2026-01-15 15:00:00",
                        "expiry": "2026-01-29",
                    }
                )
        with self.assertRaisesRegex(ValueError, "loopback"):
            OpenAlgoDataAdapter(opener=opener).load(
                {
                    "base_url": "https://example.invalid",
                    "api_key_env": "BACKTEST_OPENALGO_TEST_KEY",
                    "timestamp": "2026-01-15 15:00:00",
                    "expiry": "2026-01-29",
                }
            )

    def test_external_connectors_reject_oi_without_price(self):
        payload = nse_db_live_payload()
        payload["strikes"][0]["ce"].update(
            last_price=0, top_bid_price=0, top_ask_price=0, oi=10
        )
        with self.assertRaisesRegex(ValueError, "OI but no executable price"):
            NseDbDataAdapter(opener=lambda request, timeout: FakeResponse(payload)).load({})


if __name__ == "__main__":
    unittest.main()

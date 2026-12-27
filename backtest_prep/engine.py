import json
from importlib.util import find_spec
from pathlib import Path

from .adapters import OpenChartDownloader, SnapshotBatch, create_data_adapter, snapshots_to_mapping
from .market_scan import ScanFilters, rank_candidates
from .nse import load_official_contract
from .paper_trading import PaperTradingBot
from .research import run_research_backtests


class Engine:
    def __init__(self, adapters=None, openchart_downloader=None):
        self.adapters = adapters if adapters is not None else {
            name: create_data_adapter(name)
            for name in (
                "csv",
                "json",
                "nse_json",
                "nse_http",
                "nse_db",
                "openalgo",
                "chiraga",
                "http_json",
            )
        }
        self.openchart_downloader = openchart_downloader or OpenChartDownloader()

    def run(self, config):
        mode = config.get("mode")
        if mode == "paper":
            return self._run_paper(config)
        if mode == "research":
            return self._run_research(config)
        if mode == "market_scan":
            return self._run_market_scan(config)
        if mode == "openchart_download":
            return self.openchart_downloader.download(config)
        if mode == "export_snapshots":
            return self._export_snapshots(config)
        raise ValueError(f"unknown engine mode: {mode}")

    def _load_snapshots(self, data):
        if isinstance(data, list):
            if not data:
                raise ValueError("data source list cannot be empty")
            batches = [self._load_snapshots(item) for item in data]
            snapshots = [snapshot for batch in batches for snapshot in batch]
            metadata = [getattr(batch, "metadata", {}) or {} for batch in batches]
            granularities = {item.get("granularity", "intraday") for item in metadata}
            return SnapshotBatch(
                snapshots,
                sources=metadata,
                paper_eligible=all(item.get("paper_eligible", True) for item in metadata),
                granularity=granularities.pop() if len(granularities) == 1 else "mixed",
                timestamp_synchronization_proven=all(
                    item.get("timestamp_synchronization_proven", False) for item in metadata
                ),
            )
        adapter_name = data.get("type")
        try:
            adapter = self.adapters[adapter_name]
        except KeyError as exc:
            raise ValueError(f"unknown data adapter: {adapter_name}") from exc
        return adapter.load(data)

    def _run_paper(self, config):
        strategy = config.get("strategy", "max_pain_call_writing")
        if strategy != "max_pain_call_writing":
            raise ValueError("paper mode currently supports only max_pain_call_writing")
        snapshots = self._load_snapshots(config["data"])
        metadata = getattr(snapshots, "metadata", {}) or {}
        if metadata.get("paper_eligible") is False or metadata.get("granularity") == "eod":
            raise ValueError("EOD history cannot be used for exact intraday paper entries")
        contract = config.get("contract")
        if contract is None:
            lot_size = config["lot_size"]
            official_expiries = config["official_expiries"]
            official_contract = None
        else:
            if contract.get("type") != "nse_udiff":
                raise ValueError("paper contract currently supports only nse_udiff")
            entry_date = contract.get("entry_date", config.get("entry_date"))
            if not entry_date:
                raise ValueError("nse_udiff contract requires entry_date")
            official_contract = load_official_contract(
                contract["directory"],
                entry_date,
                max_days=15,
                expiry=contract.get("expiry"),
            )
            lot_size = official_contract["lot_size"]
            official_expiries = [official_contract["expiry"]]
        bot = PaperTradingBot(
            lot_size=lot_size,
            official_expiries=official_expiries,
            initial_cash=config.get("initial_cash", 100000),
            costs_per_order=config.get("costs_per_order", 20),
            margin_per_lot=config.get("margin_per_lot"),
        )
        result = bot.run(snapshots)
        if official_contract is not None:
            result["official_contract"] = official_contract
        return result

    def _export_snapshots(self, config):
        snapshots = self._load_snapshots(config["data"])
        output = Path(config["output"])
        output.write_text(
            json.dumps(snapshots_to_mapping(snapshots), indent=2), encoding="utf-8"
        )
        return {
            "mode": "snapshots_export",
            "output": str(output),
            "snapshots": len(snapshots),
            "quotes": sum(len(snapshot.quotes) for snapshot in snapshots),
            "metadata": getattr(snapshots, "metadata", {}),
        }

    def _run_research(self, config):
        data = config["data"]
        if data.get("type") != "chiraga":
            raise ValueError("research mode currently requires chiraga parquet input")
        paths = data.get("paths") or [data["path"]]
        return run_research_backtests(
            paths,
            lot_size=config.get("lot_size", 65),
            brokerage_per_order=config.get("brokerage_per_order", 20.0),
        )

    def _run_market_scan(self, config):
        data = config["data"]
        if data.get("type") != "json":
            raise ValueError("market_scan mode currently requires json input")
        if "path" in data:
            payload = json.loads(Path(data["path"]).read_text(encoding="utf-8"))
        elif "candidates" in data:
            payload = data["candidates"]
        else:
            raise ValueError("market_scan data requires path or candidates")
        candidates = payload["candidates"] if isinstance(payload, dict) else payload
        filters = ScanFilters(**config.get("filters", {}))
        return rank_candidates(candidates, filters)


def _module_available(name):
    try:
        return find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def plugin_status():
    return [
        {
            "name": "csv",
            "kind": "data_adapter",
            "available": True,
            "detail": "Existing snapshot CSV loader",
        },
        {
            "name": "json",
            "kind": "data_adapter",
            "available": True,
            "detail": "Local normalized snapshot JSON loader",
        },
        {
            "name": "nse_json",
            "kind": "data_adapter",
            "available": True,
            "detail": "NSE option-chain JSON to snapshot adapter",
        },
        {
            "name": "nse_http",
            "kind": "data_adapter",
            "available": True,
            "detail": "Read-only GET of a user-supplied NSE option-chain JSON URL",
        },
        {
            "name": "nse_db",
            "kind": "data_adapter",
            "available": True,
            "detail": "Loopback read-only NSE DB live chains and EOD history export; service required",
        },
        {
            "name": "openalgo",
            "kind": "data_adapter",
            "available": True,
            "detail": "Loopback read-only OpenAlgo option-chain client; local service and API key required",
        },
        {
            "name": "nse_udiff",
            "kind": "contract_adapter",
            "available": True,
            "detail": "Official local NSE UDiFF expiry and lot-size metadata; no EOD price fills",
        },
        {
            "name": "chiraga",
            "kind": "data_adapter",
            "available": _module_available("pyarrow"),
            "detail": "Chiraga Parquet input; requires pyarrow",
        },
        {
            "name": "http_json",
            "kind": "data_adapter",
            "available": True,
            "detail": "Read-only HTTP JSON with normalized snapshot schema; provider mapping required",
        },
        {
            "name": "openchart",
            "kind": "data_download",
            "available": _module_available("openchart"),
            "detail": "Optional OHLCV downloader; not an option-chain adapter",
        },
        {
            "name": "nse_udiff_download",
            "kind": "data_download",
            "available": True,
            "detail": "Bounded explicit-date official NSE UDiFF ZIP downloader; EOD data only",
        },
        {
            "name": "nse_membership",
            "kind": "data_adapter",
            "available": True,
            "detail": "Local point-in-time NSE index/F&O membership CSV loader; not option-chain data",
        },
        {
            "name": "backtrader",
            "kind": "external_engine",
            "available": False,
            "detail": "External engine is not bundled; no unified runner is claimed",
        },
        {
            "name": "nautilus_trader",
            "kind": "external_engine",
            "available": False,
            "detail": "External engine is not bundled; no unified runner is claimed",
        },
        {
            "name": "freqtrade",
            "kind": "external_engine",
            "available": False,
            "detail": "External crypto engine is not bundled; no unified runner is claimed",
        },
        {
            "name": "turing_trader",
            "kind": "external_engine",
            "available": False,
            "detail": "External engine is not bundled; no unified runner is claimed",
        },
    ]


def create_engine() -> Engine:
    return Engine()


def load_config(path) -> dict:
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("engine config must be a JSON object")
    return config

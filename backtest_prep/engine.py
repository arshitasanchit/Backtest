import json
from importlib.util import find_spec
from pathlib import Path

from .adapters import OpenChartDownloader, create_data_adapter
from .market_scan import ScanFilters, rank_candidates
from .paper_trading import PaperTradingBot
from .research import run_research_backtests


class Engine:
    def __init__(self, adapters=None, openchart_downloader=None):
        self.adapters = adapters if adapters is not None else {
            name: create_data_adapter(name)
            for name in ("csv", "nse_json", "chiraga", "http_json")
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
        raise ValueError(f"unknown engine mode: {mode}")

    def _load_snapshots(self, data):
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
        bot = PaperTradingBot(
            lot_size=config["lot_size"],
            official_expiries=config["official_expiries"],
            initial_cash=config.get("initial_cash", 100000),
            costs_per_order=config.get("costs_per_order", 20),
            margin_per_lot=config.get("margin_per_lot"),
        )
        return bot.run(snapshots)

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
            "name": "nse_json",
            "kind": "data_adapter",
            "available": True,
            "detail": "NSE option-chain JSON to snapshot adapter",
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

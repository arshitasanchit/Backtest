from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

from .data import load_snapshots_csv
from .models import ChainSnapshot, Quote
from .nse_snapshot import snapshot_from_nse_option_chain


class AdapterError(RuntimeError):
    pass


class PluginUnavailableError(AdapterError):
    pass


class SnapshotBatch(list):
    def __init__(self, values=(), **metadata):
        super().__init__(values)
        self.metadata = metadata


def _number(mapping, key, default=None):
    value = mapping.get(key)
    if value in {None, ""}:
        return default
    return float(value)


def snapshot_from_mapping(item) -> ChainSnapshot:
    timestamp = item["timestamp"]
    underlying = item["underlying"]
    expiry = item["expiry"]
    quotes = []
    for raw in item["quotes"]:
        quotes.append(
            Quote(
                timestamp=raw.get("timestamp", timestamp),
                underlying=raw.get("underlying", underlying),
                expiry=raw.get("expiry", expiry),
                strike=float(raw["strike"]),
                option_type=str(raw["option_type"]).upper(),
                bid=_number(raw, "bid"),
                ask=_number(raw, "ask"),
                last=_number(raw, "last"),
                oi=_number(raw, "oi", 0),
                volume=int(_number(raw, "volume", 0)),
                delta=_number(raw, "delta"),
                iv=_number(raw, "iv"),
            )
        )
    return ChainSnapshot(
        timestamp=timestamp,
        underlying=underlying,
        expiry=expiry,
        spot=float(item["spot"]),
        quotes=tuple(quotes),
        forward=_number(item, "forward"),
    )


def load_snapshot_mapping(payload) -> list[ChainSnapshot]:
    if isinstance(payload, dict):
        payload = payload.get("snapshots", payload.get("data"))
    if not isinstance(payload, list) or not payload:
        raise ValueError("expected a non-empty snapshots list")
    return [snapshot_from_mapping(item) for item in payload]


def snapshots_to_mapping(snapshots):
    payload = {"snapshots": [asdict(snapshot) for snapshot in snapshots]}
    metadata = getattr(snapshots, "metadata", None)
    if metadata:
        payload["metadata"] = metadata
    return payload


def _paths(config):
    paths = config.get("paths")
    if paths is None:
        paths = [config["path"]]
    if isinstance(paths, (str, Path)):
        paths = [paths]
    if not isinstance(paths, (list, tuple)) or not paths:
        raise ValueError("data config requires a non-empty path or paths list")
    return paths


def _nse_snapshot(config, payload):
    return snapshot_from_nse_option_chain(
        payload,
        timestamp=config["timestamp"],
        underlying=config.get("underlying", "NIFTY"),
        expiry=config.get("expiry"),
        spot=config.get("spot"),
        forward=config.get("forward"),
    )


class CsvDataAdapter:
    def load(self, config):
        snapshots = []
        for path in _paths(config):
            snapshots.extend(load_snapshots_csv(path))
        return sorted(snapshots, key=lambda snapshot: snapshot.timestamp)


class JsonDataAdapter:
    def load(self, config):
        snapshots = []
        for path in _paths(config):
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            snapshots.extend(load_snapshot_mapping(payload))
        return sorted(snapshots, key=lambda snapshot: snapshot.timestamp)


class NseJsonDataAdapter:
    def load(self, config):
        payload = json.loads(Path(config["path"]).read_text(encoding="utf-8"))
        return [_nse_snapshot(config, payload)]


class ChiragaDataAdapter:
    def load(self, config):
        from .chiraga import load_chiraga_snapshots

        try:
            return load_chiraga_snapshots(
                _paths(config),
                estimate_deltas=config.get("estimate_deltas", False),
            )
        except ImportError as exc:
            raise PluginUnavailableError("Chiraga Parquet adapter requires pyarrow") from exc


class HttpJsonDataAdapter:
    def __init__(self, opener=None):
        self.opener = opener or urlopen

    def _get_payload(self, config):
        headers = {"Accept": "application/json"}
        api_key_env = config.get("api_key_env")
        if api_key_env:
            api_key = os.environ.get(api_key_env)
            if not api_key:
                raise PluginUnavailableError(
                    f"API key environment variable {api_key_env} is not set"
                )
            headers[config.get("api_key_header", "X-API-Key")] = api_key
        request = Request(config["url"], headers=headers, method="GET")
        with self.opener(request, timeout=config.get("timeout", 30)) as response:
            return json.loads(response.read().decode("utf-8"))

    def load(self, config):
        return load_snapshot_mapping(self._get_payload(config))


class HttpNseJsonDataAdapter(HttpJsonDataAdapter):
    def load(self, config):
        return [_nse_snapshot(config, self._get_payload(config))]


def _datetime(value):
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


class OpenChartDownloader:
    def __init__(self, client_factory=None):
        self.client_factory = client_factory

    def download(self, config):
        factory = self.client_factory
        if factory is None:
            try:
                from openchart import NSEData
            except ImportError as exc:
                raise PluginUnavailableError(
                    "OpenChart is not installed; install openchart to use this plugin"
                ) from exc
            factory = NSEData
        client = factory()
        data = client.historical(
            config["symbol"],
            config.get("segment", "IDX"),
            _datetime(config["start"]),
            _datetime(config["end"]),
            config.get("interval", "1d"),
        )
        if not hasattr(data, "to_csv"):
            raise AdapterError("OpenChart returned unsupported data")
        output = Path(config["output"])
        data.to_csv(output)
        return {
            "mode": "openchart_download",
            "output": str(output),
            "symbol": config["symbol"],
            "segment": config.get("segment", "IDX"),
            "interval": config.get("interval", "1d"),
            "rows": len(data) if hasattr(data, "__len__") else None,
        }


def create_data_adapter(name):
    if name == "nse_db":
        from .external_adapters import NseDbDataAdapter

        return NseDbDataAdapter()
    if name == "openalgo":
        from .external_adapters import OpenAlgoDataAdapter

        return OpenAlgoDataAdapter()
    adapters = {
        "csv": CsvDataAdapter,
        "json": JsonDataAdapter,
        "nse_json": NseJsonDataAdapter,
        "nse_http": HttpNseJsonDataAdapter,
        "chiraga": ChiragaDataAdapter,
        "http_json": HttpJsonDataAdapter,
    }
    try:
        adapter_class = adapters[name]
    except KeyError as exc:
        raise ValueError(f"unknown data adapter: {name}") from exc
    return adapter_class()

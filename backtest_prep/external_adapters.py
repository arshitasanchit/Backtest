from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

from .adapters import AdapterError, HttpJsonDataAdapter, PluginUnavailableError, SnapshotBatch
from .models import ChainSnapshot, Quote


IST = timezone(timedelta(hours=5, minutes=30))


def _number(mapping, key, default=None):
    value = mapping.get(key)
    if value in {None, ""}:
        return default
    return float(value)


def _positive(mapping, key):
    value = _number(mapping, key)
    return value if value is not None and value > 0 else None


def _nonnegative(mapping, key, default=0):
    value = _number(mapping, key, default)
    if value is None:
        return default
    if value < 0:
        raise ValueError(f"{key} cannot be negative")
    return value


def _integer(mapping, key, default=0):
    value = float(_nonnegative(mapping, key, default))
    if not value.is_integer():
        raise ValueError(f"{key} must be an integer")
    return int(value)


def _iso_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d%b%y", "%d-%b-%y", "%d-%b-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unsupported expiry/date value: {value}")


def _openalgo_date(value):
    return datetime.fromisoformat(_iso_date(value)).strftime("%d%b%y").upper()


def _snapshot_timestamp(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)):
        parsed = datetime.fromtimestamp(value, timezone.utc)
    else:
        text = str(value).strip()
        parsed = None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            for fmt in (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%d-%b-%Y %H:%M:%S",
                "%d-%m-%Y %H:%M:%S",
            ):
                try:
                    parsed = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    pass
        if parsed is None:
            raise ValueError(f"unsupported snapshot timestamp: {value}")
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(IST)
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


def _local_base_url(value, port):
    base = (value or f"http://127.0.0.1:{port}").rstrip("/")
    parsed = urlparse(base)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("external data connectors require a loopback base URL without credentials")
    return base


def _quote_from_leg(timestamp, underlying, expiry, strike, option_type, leg, provider):
    if provider == "openalgo":
        bid_key, ask_key, last_key = "bid", "ask", "ltp"
        oi_key, volume_key = "oi", "volume"
        iv_key, delta_key = "implied_volatility", "delta"
    else:
        bid_key, ask_key, last_key = "top_bid_price", "top_ask_price", "last_price"
        oi_key, volume_key = "oi", "volume"
        iv_key, delta_key = "implied_volatility", "delta"
    bid = _positive(leg, bid_key)
    ask = _positive(leg, ask_key)
    last = _positive(leg, last_key)
    oi = _nonnegative(leg, oi_key, 0)
    if last is None and (bid is None or ask is None):
        if oi > 0:
            raise ValueError(f"{option_type} {strike} has OI but no executable price")
        return None
    iv = _number(leg, iv_key)
    if provider == "nse_db" and iv is not None:
        iv *= 100
    if iv is not None and iv < 0:
        raise ValueError("implied volatility cannot be negative")
    return Quote(
        timestamp=timestamp,
        underlying=underlying,
        expiry=expiry,
        strike=float(strike),
        option_type=option_type,
        bid=bid,
        ask=ask,
        last=last,
        oi=oi,
        volume=_integer(leg, volume_key, 0),
        delta=_number(leg, delta_key),
        iv=iv,
    )


def _build_snapshot(timestamp, underlying, expiry, spot, forward, rows, provider):
    quotes = []
    for row in rows:
        strike = _number(row, "strike", _number(row, "strike_price"))
        if strike is None:
            raise ValueError("each option-chain row must have a strike")
        for leg_name, option_type in (("ce", "CE"), ("pe", "PE")):
            leg = row.get(leg_name)
            if not isinstance(leg, dict):
                continue
            leg_quote = _quote_from_leg(
                timestamp, underlying, expiry, strike, option_type, leg, provider
            )
            if leg_quote is not None:
                quotes.append(leg_quote)
    if not quotes:
        raise ValueError("no executable option quotes found")
    quotes.sort(key=lambda item: (item.strike, item.option_type))
    return ChainSnapshot(
        timestamp=timestamp,
        underlying=underlying,
        expiry=expiry,
        spot=spot,
        quotes=tuple(quotes),
        forward=forward,
    )


def _common_values(config, payload):
    underlying = str(
        payload.get("symbol")
        or config.get("underlying")
        or config.get("symbol")
        or "NIFTY"
    ).upper()
    expiry_value = config.get("expiry") or payload.get("expiry") or payload.get("expiry_date")
    if expiry_value is None:
        raise ValueError("expiry is required")
    expiry = _iso_date(expiry_value)
    configured_expiry = config.get("expiry")
    if configured_expiry is not None and _iso_date(configured_expiry) != expiry:
        raise ValueError("response expiry does not match requested expiry")
    spot = (
        _positive(payload, "underlying_last_price")
        or _positive(payload, "underlying_close")
        or _positive(payload, "underlying_ltp")
        or _positive(config, "spot")
    )
    if spot is None:
        raise ValueError("positive underlying spot is required")
    forward = _positive(config, "forward")
    return underlying, expiry, spot, forward


def _nse_db_live(config, payload):
    timestamp_value = config.get("timestamp") or payload.get("nse_option_chain_timestamp")
    if timestamp_value is None:
        raise ValueError("live NSE DB snapshot requires a truthful timestamp")
    timestamp = _snapshot_timestamp(timestamp_value)
    underlying, expiry, spot, forward = _common_values(config, payload)
    snapshot = _build_snapshot(
        timestamp,
        underlying,
        expiry,
        spot,
        forward,
        payload.get("strikes") or [],
        "nse_db",
    )
    return SnapshotBatch(
        [snapshot],
        source="nse-option-chain-database",
        provider=payload.get("provider"),
        granularity="intraday",
        paper_eligible=True,
        timestamp_source="config" if config.get("timestamp") else "nse_option_chain_timestamp",
        timestamp_synchronization_proven=False,
    )


def _nse_db_history(config, payload):
    trade_date = str(payload.get("trade_date") or config["trade_date"])
    timestamp_value = config.get("timestamp") or f"{trade_date} 15:30:00"
    timestamp = _snapshot_timestamp(timestamp_value)
    underlying, expiry, spot, forward = _common_values(config, payload)
    rows = []
    for row in payload.get("strikes") or []:
        rows.append({
            "strike": row.get("strike_price"),
            "ce": {
                "last_price": row.get("ce_ltp"),
                "oi": row.get("ce_oi"),
                "volume": row.get("ce_volume"),
                "implied_volatility": row.get("ce_iv"),
                "delta": row.get("ce_delta"),
            },
            "pe": {
                "last_price": row.get("pe_ltp"),
                "oi": row.get("pe_oi"),
                "volume": row.get("pe_volume"),
                "implied_volatility": row.get("pe_iv"),
                "delta": row.get("pe_delta"),
            },
        })
    snapshot = _build_snapshot(
        timestamp, underlying, expiry, spot, forward, rows, "nse_db"
    )
    return SnapshotBatch(
        [snapshot],
        source="nse-option-chain-database",
        granularity="eod",
        paper_eligible=False,
        timestamp_source="config_eod_label" if config.get("timestamp") else "eod_close_label",
        timestamp_synchronization_proven=False,
    )


class NseDbDataAdapter(HttpJsonDataAdapter):
    def load(self, config):
        kind = config.get("kind", "live")
        base = _local_base_url(config.get("base_url"), 8001)
        symbol = str(config.get("symbol", "NIFTY")).upper()
        if kind == "live":
            url = f"{base}/api/live/{quote(symbol, safe='')}/option-chain"
            payload = self._get_payload({**config, "url": url})
            return _nse_db_live(config, payload)
        if kind == "history":
            query = {"trade_date": config["trade_date"]}
            if config.get("expiry_date"):
                query["expiry_date"] = _iso_date(config["expiry_date"])
            url = (
                f"{base}/api/symbol/{quote(symbol, safe='')}/option-chain-history?"
                f"{urlencode(query)}"
            )
            payload = self._get_payload({**config, "url": url})
            return _nse_db_history(config, payload)
        raise ValueError("nse_db kind must be live or history")


class OpenAlgoDataAdapter:
    def __init__(self, opener=None):
        self.opener = opener or urlopen

    def load(self, config):
        if config.get("kind", "live") != "live":
            raise ValueError("OpenAlgo connector currently supports live option chain only")
        base = _local_base_url(config.get("base_url"), 5000)
        if config.get("api_key"):
            raise ValueError("OpenAlgo API keys must use api_key_env, not inline config")
        api_key_env = config.get("api_key_env")
        if not api_key_env:
            raise PluginUnavailableError("OpenAlgo requires api_key_env naming its environment variable")
        api_key = os.environ.get(api_key_env)
        if not api_key:
            raise PluginUnavailableError(
                f"API key environment variable {api_key_env} is not set"
            )
        if not config.get("timestamp"):
            raise ValueError("OpenAlgo live adapter requires an explicit quote timestamp")
        timestamp = _snapshot_timestamp(config["timestamp"])
        expiry_value = config.get("expiry") or config.get("expiry_date")
        if expiry_value is None:
            raise ValueError("OpenAlgo live adapter requires official expiry")
        body = {
            "apikey": api_key,
            "underlying": str(config.get("underlying", "NIFTY")).upper(),
            "exchange": config.get("exchange", "NSE_INDEX"),
            "expiry_date": _openalgo_date(expiry_value),
            "with_greeks": config.get("with_greeks", True),
        }
        if config.get("strike_count") is not None:
            strike_count = int(config["strike_count"])
            if not 1 <= strike_count <= 100:
                raise ValueError("strike_count must be between 1 and 100")
            body["strike_count"] = strike_count
        if config.get("interest_rate") is not None:
            body["interest_rate"] = float(config["interest_rate"])
        request = Request(
            f"{base}/api/v1/optionchain",
            data=json.dumps(body).encode("utf-8"),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            method="POST",
        )
        with self.opener(request, timeout=config.get("timeout", 30)) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("status") != "success":
            raise AdapterError("OpenAlgo option-chain request failed")
        return self._snapshot(config, payload, timestamp)

    def _snapshot(self, config, payload, timestamp):
        underlying, expiry, spot, forward = _common_values(config, payload)
        snapshot = _build_snapshot(
            timestamp,
            underlying,
            expiry,
            spot,
            forward,
            payload.get("chain") or [],
            "openalgo",
        )
        return SnapshotBatch(
            [snapshot],
            source="openalgo",
            granularity="intraday",
            paper_eligible=True,
            timestamp_source="config",
            timestamp_synchronization_proven=False,
            provider_forward_ignored=True,
        )

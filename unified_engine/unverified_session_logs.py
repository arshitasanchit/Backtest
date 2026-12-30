"""Unverified research parser for nagarhimanshu37/nifty-session-logs.

Timestamps are preserved exactly, including milliseconds. No rounding to 15:00 is performed.
Missing legs and quotes remain NaN, and every frame is marked unverified.
"""
from __future__ import annotations

import gzip
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

SOURCE_NAME = "nagarhimanshu37/nifty-session-logs"
VERIFICATION_STATUS = "unverified"
IST_TIMEZONE = ZoneInfo("Asia/Kolkata")


@dataclass
class UnverifiedSessionLogResult:
    frames: list[pd.DataFrame] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    provenance: dict = field(default_factory=lambda: {
        "source": SOURCE_NAME,
        "verification_status": VERIFICATION_STATUS,
        "official_metadata": False,
        "notes": [
            "Third-party dataset; Upstox-sourced claims are not independently authorized",
            "Timestamps are preserved exactly and are never rounded to 15:00",
            "Missing legs and quotes remain NaN",
        ],
    })


def _timestamp(value: str) -> str:
    parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S.%f")
    return parsed.replace(tzinfo=IST_TIMEZONE).isoformat()


def _number(value):
    if value is None:
        return np.nan
    try:
        return float(value)
    except (TypeError, ValueError):
        return np.nan


def _leg_values(leg: dict | None, prefix: str) -> dict:
    leg = leg or {}
    return {
        f"{prefix}_oi": _number(leg.get("oi")),
        f"{prefix}_bid": _number(leg.get("bid")),
        f"{prefix}_ask": _number(leg.get("ask")),
        f"{prefix}_last": _number(leg.get("ltp")),
    }


def _parse_line(line: str) -> list[dict]:
    payload = json.loads(line)
    timestamp = _timestamp(payload["timestamp"])
    chain = payload.get("option_chain") or []
    if not chain:
        raise ValueError("missing option_chain")
    future = payload.get("future") or {}
    contract_info = future.get("contract_info") or {}
    spot = (payload.get("spot") or {}).get("ltp")
    future_price = future.get("ltp")
    rows = []
    for chain_row in chain:
        strike = _number(chain_row.get("strike"))
        if not np.isfinite(strike):
            raise ValueError("invalid strike")
        row = {
            "timestamp": timestamp,
            "expiry": chain_row.get("expiry") or contract_info.get("expiry"),
            "symbol": "NIFTY",
            "segment": "INDEX_OPTIONS",
            "lot_size": _number(contract_info.get("lot_size")),
            "strike": strike,
            "spot": _number(spot),
            "future": _number(future_price),
            "verification_status": VERIFICATION_STATUS,
        }
        row.update(_leg_values(chain_row.get("call"), "ce"))
        row.update(_leg_values(chain_row.get("put"), "pe"))
        rows.append(row)
    return rows


def _read_lines(path: Path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            yield from handle
    else:
        with path.open(encoding="utf-8") as handle:
            yield from handle


def load_session_log_frames(paths) -> UnverifiedSessionLogResult:
    if isinstance(paths, (str, Path)):
        path = Path(paths)
        if path.is_dir():
            files = sorted(path.rglob("*.jsonl.gz")) + sorted(path.rglob("*.jsonl"))
        else:
            files = [path]
    else:
        files = [Path(item) for item in paths]
    result = UnverifiedSessionLogResult()
    for path in files:
        rows = []
        try:
            for line_number, line in enumerate(_read_lines(path), start=1):
                if not line.strip():
                    continue
                try:
                    rows.extend(_parse_line(line))
                except Exception as error:
                    result.rejected.append({"path": str(path), "line": line_number, "reason": str(error)})
            if rows:
                result.frames.append(pd.DataFrame(rows))
            elif not result.rejected:
                result.rejected.append({"path": str(path), "reason": "no valid snapshots"})
        except Exception as error:
            result.rejected.append({"path": str(path), "reason": str(error)})
    return result

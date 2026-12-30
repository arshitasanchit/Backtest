"""Unverified research parser for hellomohanakrishnan/NseOptionsChainData.

This parser does not establish exchange authorization or official metadata.
Missing OI and quotes remain NaN; they are never converted to zero.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

SOURCE_NAME = "hellomohanakrishnan/NseOptionsChainData"
VERIFICATION_STATUS = "unverified"
IST_TIMEZONE = ZoneInfo("Asia/Kolkata")


@dataclass
class UnverifiedLoadResult:
    frames: list[pd.DataFrame] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    provenance: dict = field(default_factory=lambda: {
        "source": SOURCE_NAME,
        "verification_status": VERIFICATION_STATUS,
        "official_metadata": False,
        "notes": [
            "Third-party repository; exchange authorization is not established",
            "Missing OI and quotes remain NaN and are never filled",
        ],
    })


def _number(value):
    if value is None:
        return np.nan
    text = str(value).strip().replace(",", "")
    if not text or text == "-":
        return np.nan
    try:
        return float(text)
    except (TypeError, ValueError):
        return np.nan


def _timestamp(value):
    if not value:
        return pd.NaT
    text = str(value).replace("Hours IST", "").strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed.replace(tzinfo=IST_TIMEZONE).isoformat()
        except ValueError:
            continue
    return pd.NaT


def _expiry(value):
    if not value:
        return None
    text = str(value).strip().title()
    try:
        return datetime.strptime(text, "%d%b%Y").date().isoformat()
    except ValueError:
        return None


def _leg(row: dict, source_prefix: str, target_prefix: str) -> dict:
    return {
        f"{target_prefix}_oi": _number(row.get(f"{source_prefix}OpenInterest")),
        f"{target_prefix}_bid": _number(row.get(f"{source_prefix}BidPrice")),
        f"{target_prefix}_ask": _number(row.get(f"{source_prefix}OfferPrice")),
        f"{target_prefix}_last": _number(row.get(f"{source_prefix}LTP")),
    }


def load_hellomohan_frames(path: str | Path, *, segment: str) -> UnverifiedLoadResult:
    segment = str(segment).strip().upper()
    if segment not in {"INDEX_OPTIONS", "STOCK_OPTIONS"}:
        raise ValueError("segment must be explicitly supplied as INDEX_OPTIONS or STOCK_OPTIONS")
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a symbol-keyed JSON object")
    result = UnverifiedLoadResult()
    for symbol, record in payload.items():
        if not isinstance(record, dict) or not isinstance(record.get("optionChain"), list):
            result.rejected.append({"symbol": symbol, "reason": "missing optionChain"})
            continue
        timestamp = _timestamp(record.get("asOn"))
        expiry = _expiry(record.get("expiryDate"))
        lot_size = _number(record.get("lotSize"))
        if pd.isna(timestamp) or expiry is None or not np.isfinite(lot_size) or lot_size <= 0 or int(lot_size) != lot_size:
            result.rejected.append({"symbol": symbol, "reason": "invalid timestamp, expiry, or lot size"})
            continue
        spot = _number((record.get("stPrice") or {}).get("lastPrice"))
        rows = []
        for chain_row in record["optionChain"]:
            strike = _number(chain_row.get("strikePrice"))
            if not np.isfinite(strike):
                rows = []
                break
            row = {
                "timestamp": timestamp,
                "expiry": expiry,
                "symbol": str(symbol).strip().upper(),
                "segment": segment,
                "lot_size": int(lot_size),
                "strike": strike,
                "spot": spot,
                "verification_status": VERIFICATION_STATUS,
            }
            row.update(_leg(chain_row, "ci", "ce"))
            row.update(_leg(chain_row, "po", "pe"))
            rows.append(row)
        if not rows:
            result.rejected.append({"symbol": symbol, "reason": "invalid or empty optionChain"})
            continue
        result.frames.append(pd.DataFrame(rows))
    return result

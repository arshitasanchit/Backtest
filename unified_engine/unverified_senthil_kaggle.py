"""Unverified research parser for senthilkumarvaithi/historical-nifty-options-2024-all-expiries.

The parser preserves source values and marks every frame as unverified. It does not infer
lot size, spot, future, bid, ask, official metadata, or exchange authorization.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from max_pain_call_writing import _pivot_long_frame

SOURCE_NAME = "senthilkumarvaithi/historical-nifty-options-2024-all-expiries"
VERIFICATION_STATUS = "unverified"
IST_TIMEZONE = ZoneInfo("Asia/Kolkata")
FILENAME_PATTERN = re.compile(
    r"^NIFTY-(\d{2}[A-Z]{3}\d{2})-(\d{2}[A-Z]{3}\d{2})\.csv$",
    re.IGNORECASE,
)


@dataclass
class UnverifiedSenthilLoadResult:
    frames: list[pd.DataFrame] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    provenance: dict = field(default_factory=lambda: {
        "source": SOURCE_NAME,
        "verification_status": VERIFICATION_STATUS,
        "official_metadata": False,
        "notes": [
            "Third-party Kaggle dataset; exchange authorization is not established",
            "Zero OI values are preserved as supplied and are not validated as reported OI",
            "Lot size, spot, future, bid, and ask are not inferred",
        ],
    })


def _parse_date(value: str):
    return datetime.strptime(value.upper(), "%d%b%y").date()


def _timestamp(trade_date, value) -> str:
    text = str(value).strip()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            parsed = datetime.strptime(f"{trade_date.isoformat()} {text}", f"%Y-%m-%d {fmt}")
            return parsed.replace(tzinfo=IST_TIMEZONE).isoformat()
        except ValueError:
            continue
    raise ValueError(f"invalid timestamp: {value}")


def _load_file(path: Path) -> pd.DataFrame:
    match = FILENAME_PATTERN.match(path.name)
    if not match:
        raise ValueError("filename must be NIFTY-{expiry}-{trade-date}.csv")
    expiry = _parse_date(match.group(1))
    trade_date = _parse_date(match.group(2))
    frame = pd.read_csv(path)
    required = {
        "datetime",
        "strike_price",
        "right",
        "open",
        "high",
        "low",
        "close",
        "open_interest",
        "volume",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    long_frame = pd.DataFrame({
        "timestamp": frame["datetime"].map(lambda value: _timestamp(trade_date, value)),
        "expiry": expiry.isoformat(),
        "symbol": "NIFTY",
        "segment": "INDEX_OPTIONS",
        "strike": pd.to_numeric(frame["strike_price"], errors="coerce"),
        "option_type": frame["right"].astype(str).str.upper(),
        "oi": pd.to_numeric(frame["open_interest"], errors="coerce"),
        "last": pd.to_numeric(frame["close"], errors="coerce"),
        "bid": np.nan,
        "ask": np.nan,
        "lot_size": np.nan,
        "spot": np.nan,
        "future": np.nan,
    })
    if long_frame["strike"].isna().any() or not set(long_frame["option_type"]).issubset({"CE", "PE"}):
        raise ValueError("invalid strike or option type")
    wide_frame = _pivot_long_frame(long_frame)
    wide_frame["verification_status"] = VERIFICATION_STATUS
    return wide_frame


def load_senthil_kaggle_frames(paths) -> UnverifiedSenthilLoadResult:
    if isinstance(paths, (str, Path)):
        path = Path(paths)
        files = sorted(path.rglob("*.csv")) if path.is_dir() else [path]
    else:
        files = [Path(item) for item in paths]
    result = UnverifiedSenthilLoadResult()
    for path in files:
        try:
            result.frames.append(_load_file(path))
        except Exception as error:
            result.rejected.append({"path": str(path), "reason": str(error)})
    return result

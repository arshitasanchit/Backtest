"""Build candidate contract metadata from NSE bhavcopy and expiry calendars.

Candidate rows are not official verification. The strict metadata loader rejects
rows whose verification_status is not "official".
"""
from __future__ import annotations

import csv
import io
import math
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd


@dataclass
class MetadataBuildResult:
    rows: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    skipped_weekly: int = 0


def _calendar_entries(paths) -> dict[tuple[str, str, str], dict]:
    if isinstance(paths, (str, Path)):
        paths = [paths]
    entries = {}
    for path in paths:
        frame = pd.read_csv(path)
        required = {"expiry_date", "underlying", "segment", "expiry_type"}
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"calendar {path} missing columns: {sorted(missing)}")
        for _, row in frame.iterrows():
            expiry_timestamp = pd.Timestamp(row["expiry_date"])
            if pd.isna(expiry_timestamp):
                raise ValueError(f"calendar {path} contains an invalid expiry date")
            expiry = expiry_timestamp.date().isoformat()
            segment = str(row["segment"]).strip().lower()
            underlying = str(row["underlying"]).strip().upper()
            expiry_type = str(row["expiry_type"]).strip().lower()
            status = str(row.get("status", "history")).strip().lower()
            if not status or status == "nan":
                status = "history"
            key = (segment, underlying, expiry)
            entry = {"expiry_type": expiry_type, "status": status, "source": str(path)}
            if key in entries:
                previous = entries[key]
                if previous["expiry_type"] != expiry_type:
                    raise ValueError(f"conflicting calendar entries for {key}")
                precedence = {"computed": 0, "history": 1, "listed": 2}
                if precedence.get(status, -1) > precedence.get(previous["status"], -1):
                    entries[key] = entry
                continue
            entries[key] = entry
    return entries


def _bhavcopy_rows(path: str | Path):
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not names:
            raise ValueError("bhavcopy ZIP contains no CSV")
        with archive.open(names[0]) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace")
            yield from csv.DictReader(text)


def _strike_text(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def build_metadata_candidates(bhavcopy_path: str | Path, calendar_paths) -> MetadataBuildResult:
    calendar = _calendar_entries(calendar_paths)
    groups = {}
    for row in _bhavcopy_rows(bhavcopy_path):
        instrument = str(row.get("FinInstrmTp", "")).strip().upper()
        option_type = str(row.get("OptnTp", "")).strip().upper()
        if instrument not in {"IDO", "STO"} or option_type not in {"CE", "PE"}:
            continue
        symbol = str(row.get("TckrSymb", "")).strip().upper()
        expiry = str(row.get("XpryDt", "")).strip()
        if not symbol or not expiry:
            continue
        segment = "INDEX_OPTIONS" if instrument == "IDO" else "STOCK_OPTIONS"
        groups.setdefault((symbol, expiry, segment), []).append(row)

    result = MetadataBuildResult()
    for (symbol, expiry, segment), rows in sorted(groups.items()):
        calendar_segment = "index" if segment == "INDEX_OPTIONS" else "stock"
        calendar_symbol = symbol if segment == "INDEX_OPTIONS" else "STOCKS"
        calendar_key = (calendar_segment, calendar_symbol, expiry)
        calendar_entry = calendar.get(calendar_key)
        if calendar_entry is None:
            result.rejected.append({"symbol": symbol, "expiry": expiry, "reason": "monthly classification missing; no inference"})
            continue
        if calendar_entry["expiry_type"] != "monthly":
            result.skipped_weekly += 1
            continue
        if calendar_entry["status"] == "computed":
            result.rejected.append({"symbol": symbol, "expiry": expiry, "reason": "calendar date is computed, not listed"})
            continue
        try:
            lots = {int(float(row["NewBrdLotQty"])) for row in rows}
        except (KeyError, TypeError, ValueError):
            lots = set()
        if len(lots) != 1 or next(iter(lots)) <= 0:
            result.rejected.append({"symbol": symbol, "expiry": expiry, "reason": "official lot size missing or inconsistent"})
            continue
        by_strike = {}
        invalid_strike = False
        for row in rows:
            try:
                strike = float(row["StrkPric"])
            except (KeyError, TypeError, ValueError):
                invalid_strike = True
                continue
            if not math.isfinite(strike):
                invalid_strike = True
                continue
            by_strike.setdefault(strike, set()).add(str(row["OptnTp"]).strip().upper())
        if invalid_strike or not by_strike or any(types != {"CE", "PE"} for types in by_strike.values()):
            result.rejected.append({"symbol": symbol, "expiry": expiry, "reason": "listed chain is not complete two-sided CE/PE"})
            continue
        strikes = sorted(by_strike)
        result.rows.append({
            "symbol": symbol,
            "expiry": expiry,
            "contract_type": "monthly",
            "lot_size": next(iter(lots)),
            "segment": segment,
            "listed_strikes": ";".join(_strike_text(strike) for strike in strikes),
            "verification_status": "candidate",
            "provenance": "NSE F&O bhavcopy + expiry-calendar cross-check; candidate only",
        })
    return result


def write_metadata_candidates(result: MetadataBuildResult, path: str | Path):
    frame = pd.DataFrame(result.rows)
    columns = [
        "symbol",
        "expiry",
        "contract_type",
        "lot_size",
        "segment",
        "listed_strikes",
        "verification_status",
        "provenance",
    ]
    if frame.empty:
        frame = pd.DataFrame(columns=columns)
    frame.to_csv(path, index=False, columns=columns)

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path


REQUIRED_COLUMNS = {"symbol", "valid_from", "valid_to"}


def _text(value):
    return "" if value is None else str(value).strip()


def _date(value, field, *, required=False):
    text = _text(value)
    if not text:
        if required:
            raise ValueError(f"{field} is required")
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"invalid {field}: {value}; expected YYYY-MM-DD") from exc
    if parsed.isoformat() != text:
        raise ValueError(f"invalid {field}: {value}; expected YYYY-MM-DD")
    return parsed


def load_membership_rows(path):
    rows = []
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = set(reader.fieldnames or [])
        missing = REQUIRED_COLUMNS - fieldnames
        if missing:
            raise ValueError(f"membership CSV missing columns: {', '.join(sorted(missing))}")
        for line_number, row in enumerate(reader, start=2):
            symbol = _text(row.get("symbol"))
            if not symbol:
                raise ValueError(f"membership CSV row {line_number} has no symbol")
            valid_from = _date(row.get("valid_from"), f"row {line_number} valid_from", required=True)
            valid_to = _date(row.get("valid_to"), f"row {line_number} valid_to")
            if valid_to is not None and valid_to <= valid_from:
                raise ValueError(f"membership CSV row {line_number} valid_to must be after valid_from")
            normalized = {key: _text(value) for key, value in row.items() if key is not None}
            normalized["symbol"] = symbol
            normalized["valid_from"] = valid_from.isoformat()
            normalized["valid_to"] = valid_to.isoformat() if valid_to else ""
            if normalized.get("index_name"):
                normalized["index_name"] = _text(row.get("index_name"))
            rows.append(normalized)
    if not rows:
        raise ValueError("membership CSV contains no data rows")
    return rows


def members_on(rows, as_of, *, index=None, symbol=None):
    day = _date(as_of, "as_of", required=True)
    if index is not None and not any(row.get("index_name") for row in rows):
        raise ValueError("index filter requires an index membership CSV")
    wanted_symbol = _text(symbol).upper() if symbol is not None else None
    wanted_index = _text(index).casefold() if index is not None else None
    selected = []
    for row in rows:
        if wanted_index is not None and _text(row.get("index_name")).casefold() != wanted_index:
            continue
        if wanted_symbol is not None and row["symbol"].upper() != wanted_symbol:
            continue
        valid_from = _date(row["valid_from"], "valid_from", required=True)
        valid_to = _date(row["valid_to"], "valid_to") if row.get("valid_to") else None
        if valid_from <= day and (valid_to is None or day < valid_to):
            selected.append(row)
    selected.sort(key=lambda row: (row.get("index_name", ""), row["symbol"], row["valid_from"]))
    return selected


def membership_result(path, as_of, *, index=None, symbol=None):
    rows = load_membership_rows(path)
    selected = members_on(rows, as_of, index=index, symbol=symbol)
    day = _date(as_of, "as_of", required=True).isoformat()
    return {
        "as_of": day,
        "source": str(path),
        "data_kind": "point_in_time_membership",
        "count": len(selected),
        "symbols": sorted({row["symbol"] for row in selected}),
        "intervals": selected,
        "index": index,
        "symbol": symbol,
        "paper_eligible": False,
        "option_chain_data": False,
        "coverage_note": "Half-open intervals: valid_from <= as_of < valid_to; blank valid_to means no exit announced.",
    }

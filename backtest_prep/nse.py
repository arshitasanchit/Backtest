import csv
import io
import zipfile
from datetime import date
from pathlib import Path

from .metrics import compute_metrics
from .models import ChainSnapshot, Quote, Trade
from .strategies.max_pain import select_max_pain_call


def _number(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def read_udiff_rows(path):
    with zipfile.ZipFile(path) as archive:
        name = archive.namelist()[0]
        with archive.open(name) as handle:
            return list(csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8-sig", errors="replace")))


def _rows_for_day(directory, day):
    matches = sorted(Path(directory).glob(f"*_{day.replace('-', '')}_F_0000.csv.zip"))
    if not matches:
        raise FileNotFoundError(f"NSE UDiFF file missing for {day}")
    return read_udiff_rows(matches[0])


def _option_rows(rows, expiry):
    return [
        row for row in rows
        if row.get("TckrSymb") == "NIFTY"
        and row.get("FinInstrmTp") == "IDO"
        and row.get("XpryDt") == expiry
        and row.get("OptnTp") in {"CE", "PE"}
        and _number(row.get("StrkPric")) > 0
    ]


def _future_rows(rows, expiry):
    return [
        row for row in rows
        if row.get("TckrSymb") == "NIFTY"
        and row.get("FinInstrmTp") == "IDF"
        and row.get("XpryDt") == expiry
    ]


def monthly_expiry_from_rows(rows, entry_day, max_days=14):
    entry_date = date.fromisoformat(entry_day)
    expiries = sorted({
        row["XpryDt"] for row in rows
        if row.get("TckrSymb") == "NIFTY"
        and row.get("FinInstrmTp") == "IDF"
        and row.get("XpryDt")
    })
    eligible = [
        expiry for expiry in expiries
        if 0 <= (date.fromisoformat(expiry) - entry_date).days <= max_days
    ]
    return min(eligible) if eligible else None


def load_official_contract(directory, entry_day, max_days=15, expiry=None):
    rows = _rows_for_day(directory, entry_day)
    entry_date = date.fromisoformat(entry_day)
    expiries = sorted({
        row["XpryDt"]
        for row in rows
        if row.get("TckrSymb") == "NIFTY"
        and row.get("FinInstrmTp") == "IDF"
        and row.get("XpryDt")
    })
    eligible = [
        value for value in expiries
        if 0 <= (date.fromisoformat(value) - entry_date).days <= max_days
    ]
    if expiry is None:
        if len(eligible) != 1:
            raise ValueError(
                "official monthly expiry is missing or ambiguous; supply contract.expiry"
            )
        expiry = eligible[0]
    else:
        expiry = str(expiry)
        if expiry not in eligible:
            raise ValueError("requested official expiry is not in the eligible UDiFF contracts")
    options = _option_rows(rows, expiry)
    lots = sorted({
        int(_number(row.get("NewBrdLotQty")))
        for row in options
        if _number(row.get("NewBrdLotQty")) > 0
    })
    if len(lots) != 1:
        raise ValueError(f"official lot size is missing or ambiguous for {expiry}")
    return {
        "entry_date": entry_day,
        "expiry": expiry,
        "lot_size": lots[0],
        "source": "NSE F&O UDiFF official contract metadata",
    }


def _snapshot(rows, expiry, timestamp, atm):
    quotes = tuple(
        Quote(
            timestamp=timestamp,
            underlying="NIFTY",
            expiry=expiry,
            strike=_number(row["StrkPric"]),
            option_type=row["OptnTp"],
            last=_number(row.get("ClsPric")),
            oi=int(_number(row.get("OpnIntrst"))),
            volume=int(_number(row.get("TtlTradgVol"))),
        )
        for row in rows
    )
    return ChainSnapshot(timestamp, "NIFTY", expiry, atm, quotes)


def build_proxy_trade(entry_rows, exit_rows, future_rows, entry, exit_, published_pnl):
    entry_day = entry[:10]
    exit_day = exit_[:10]
    base = {
        "entry": entry_day,
        "exit": exit_day,
        "published_pnl": published_pnl,
        "source": "NSE F&O UDiFF EOD proxy",
    }
    expiry = monthly_expiry_from_rows(entry_rows + future_rows, entry_day, 15)
    if expiry is None:
        return {**base, "status": "skipped", "reason": "monthly contract or future missing"}
    if expiry != exit_day:
        return {**base, "status": "skipped", "reason": "published expiry does not match official monthly contract"}
    entry_options = _option_rows(entry_rows, expiry)
    exit_options = _option_rows(exit_rows, expiry)
    futures = _future_rows(future_rows, expiry)
    if not entry_options or not exit_options or not futures:
        return {**base, "status": "skipped", "reason": "monthly contract or future missing"}
    atm = _number(futures[0].get("ClsPric"))
    if atm <= 0:
        return {**base, "status": "skipped", "reason": "monthly future price missing"}
    timestamp = f"{entry_day} 15:30:00"
    snapshot = _snapshot(entry_options, expiry, timestamp, atm)
    selection = select_max_pain_call(snapshot, 1, allow_late_entry=True)
    if selection is None:
        return {**base, "status": "skipped", "reason": "no qualifying max-pain call"}
    selected = selection.legs[0].quote
    entry_row = next(
        row for row in entry_options
        if row["OptnTp"] == selected.option_type and _number(row["StrkPric"]) == selected.strike
    )
    exit_row = next(
        (row for row in exit_options if row["OptnTp"] == selected.option_type and _number(row["StrkPric"]) == selected.strike),
        None,
    )
    if exit_row is None:
        return {**base, "status": "skipped", "reason": "selected call missing at exit"}
    quantity = int(_number(entry_row.get("NewBrdLotQty")))
    if quantity <= 0:
        return {**base, "status": "skipped", "reason": "official lot size missing"}
    entry_price = _number(entry_row.get("ClsPric"))
    exit_price = _number(exit_row.get("ClsPric"))
    proxy_pnl = (entry_price - exit_price) * quantity
    return {
        **base,
        "status": "ok",
        "strike": selected.strike,
        "max_pain": selection.metadata["max_pain"],
        "atm_future": atm,
        "lot_size": quantity,
        "entry_close": entry_price,
        "exit_close": exit_price,
        "proxy_gross_pnl": proxy_pnl,
        "difference_from_published": proxy_pnl - published_pnl,
    }


def run_nse_contract_checks(payload, directory):
    records = []
    for entry, exit_, published_pnl, reason in payload["result"]["tr"]:
        entry_day = entry[:10]
        try:
            rows = _rows_for_day(directory, entry_day)
            expiry = monthly_expiry_from_rows(rows, entry_day, 15 if reason == "monthly expiry" else 14)
            options = _option_rows(rows, expiry) if expiry else []
            lots = sorted({int(_number(row.get("NewBrdLotQty"))) for row in options if _number(row.get("NewBrdLotQty"))})
            record = {
                "entry": entry_day,
                "published_exit": exit_[:10],
                "published_pnl": published_pnl,
                "exit_reason": reason,
                "official_monthly_expiry": expiry,
                "days_to_expiry": (date.fromisoformat(expiry) - date.fromisoformat(entry_day)).days if expiry else None,
                "official_lot_sizes": lots,
                "monthly_option_rows": len(options),
                "status": "ok" if expiry and options else "skipped",
            }
            if reason == "monthly expiry":
                record["expiry_matches_published"] = expiry == exit_[:10]
        except (FileNotFoundError, ValueError) as error:
            record = {
                "entry": entry_day,
                "published_exit": exit_[:10],
                "published_pnl": published_pnl,
                "status": "error",
                "reason": str(error),
            }
        records.append(record)
    return {
        "strategy": payload["entry"]["id"],
        "source": "NSE F&O UDiFF official contract calendar",
        "data": {"published_trades": len(records), "checked_trades": sum(record["status"] == "ok" for record in records)},
        "assumptions": [
            "Monthly expiry is selected from official NIFTY futures expiries within the published 14- or 15-day entry window.",
            "No last-Tuesday inference is used, so holiday-shifted monthly expiries are preserved.",
            "This validates contract dates and lot sizes only; it does not reconstruct Jade Lizard legs or fills.",
        ],
        "trades": records,
    }


def run_nse_eod_proxy(payload, directory):
    records = []
    source_files = set()
    for entry, exit_, published_pnl, _ in payload["result"]["tr"]:
        try:
            entry_rows = _rows_for_day(directory, entry[:10])
            exit_rows = _rows_for_day(directory, exit_[:10])
            source_files.add(entry[:10])
            source_files.add(exit_[:10])
            record = build_proxy_trade(entry_rows, exit_rows, entry_rows, entry, exit_, published_pnl)
        except (FileNotFoundError, StopIteration, ValueError) as error:
            record = {
                "entry": entry[:10],
                "exit": exit_[:10],
                "published_pnl": published_pnl,
                "status": "error",
                "reason": str(error),
            }
        records.append(record)
    closed = [record for record in records if record["status"] == "ok"]
    proxy_trades = [
        Trade("nse_eod_proxy", record["entry"], record["exit"], "NIFTY", 1, record["proxy_gross_pnl"])
        for record in closed
    ]
    published_trades = [
        Trade("published", record["entry"], record["exit"], "NIFTY", 1, record["published_pnl"])
        for record in records
    ]
    proxy_metrics = compute_metrics(proxy_trades)
    published_metrics = compute_metrics(published_trades)
    comparison_complete = len(closed) == len(records)
    return {
        "strategy": payload["entry"]["id"],
        "source": "NSE F&O UDiFF end-of-day proxy",
        "data": {
            "published_trades": len(records),
            "closed_proxy_trades": len(closed),
            "source_days": len(source_files),
        },
        "assumptions": [
            "EOD UDiFF close prices and EOD open interest are used; this is not the published 15:00/15:15 intraday backtest.",
            "ATM for the max-pain band is the monthly NIFTY future close.",
            "Exit uses the expiry-day EOD close, not a 15:15 fill or an option settlement price.",
            "Lot size comes from the official NewBrdLotQty field.",
            "No brokerage, taxes, slippage, or new entry signals are included.",
        ],
        "metrics_gross": proxy_metrics,
        "published_metrics_gross": published_metrics,
        "comparison_complete": comparison_complete,
        "total_difference_from_published": proxy_metrics["gross_pnl"] - published_metrics["gross_pnl"] if comparison_complete else None,
        "exact_trade_matches": sum(
            abs(record["proxy_gross_pnl"] - record["published_pnl"]) <= 0.01
            for record in closed
        ),
        "trades": records,
    }

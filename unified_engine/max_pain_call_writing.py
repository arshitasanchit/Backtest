from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from indian_costs import IndianCostModel, ProductType, Segment

IST_TIMEZONE = "Asia/Kolkata"
ENTRY_TIME = time(15, 0, 0)
EXIT_TIME = time(15, 15, 0)
STRATEGY_NAME = "max_pain_call_writing"


@dataclass(frozen=True)
class OfficialMetadata:
    expiry: date
    lot_size: int
    listed_strikes: tuple[float, ...]
    contract_type: str = "monthly"
    symbol: str = "NIFTY"

    def __post_init__(self):
        expiry = pd.Timestamp(self.expiry).date()
        strikes = tuple(sorted({float(value) for value in self.listed_strikes}))
        symbol = str(self.symbol).upper()
        if symbol != "NIFTY":
            raise ValueError("only NIFTY contracts are allowed")
        if self.contract_type != "monthly":
            raise ValueError("only official monthly contracts are allowed")
        if int(self.lot_size) != self.lot_size or self.lot_size <= 0:
            raise ValueError("official lot size must be a positive whole number")
        if not strikes or any(value <= 0 for value in strikes):
            raise ValueError("official listed strikes are required")
        object.__setattr__(self, "expiry", expiry)
        object.__setattr__(self, "listed_strikes", strikes)
        object.__setattr__(self, "lot_size", int(self.lot_size))
        object.__setattr__(self, "symbol", symbol)

    @classmethod
    def from_row(cls, row: Mapping) -> "OfficialMetadata":
        raw_strikes = row["listed_strikes"]
        if isinstance(raw_strikes, str):
            values = [value for value in raw_strikes.replace(",", ";").split(";") if value.strip()]
        else:
            values = list(raw_strikes)
        return cls(
            expiry=pd.Timestamp(row["expiry"]).date(),
            lot_size=int(row["lot_size"]),
            listed_strikes=tuple(float(value) for value in values),
            contract_type=str(row["contract_type"]).strip().lower(),
            symbol=str(row.get("symbol", "NIFTY")).strip().upper(),
        )


@dataclass(frozen=True)
class PainResult:
    atm_reference: str
    atm_reference_price: float
    atm_strike: float
    window_start: float
    window_end: float
    max_pain_strike: float
    max_pain_value: float


@dataclass(frozen=True)
class Opportunity:
    symbol: str
    expiry: date
    entry_time: datetime
    lot_size: int
    atm_reference: str
    atm_reference_price: float
    atm_strike: float
    window_start: float
    window_end: float
    max_pain_strike: float
    max_pain_value: float
    target_strike: float
    sell_strike: float
    entry_price: float
    gross_entry_credit: float
    entry_cost: float
    net_entry_credit: float

    @property
    def entry_date(self) -> date:
        return self.entry_time.date()


@dataclass
class ScanResult:
    opportunities: list[Opportunity] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)


@dataclass
class Trade:
    opportunity: Opportunity
    exit_time: datetime
    exit_price: float
    gross_pnl: float
    charges: float
    net_pnl: float


@dataclass
class BacktestResult:
    trades: list[Trade] = field(default_factory=list)
    unclosed: list[Opportunity] = field(default_factory=list)
    initial_capital: float = 100000.0

    def summary(self) -> dict:
        pnl = [trade.net_pnl for trade in self.trades]
        winners = [value for value in pnl if value > 0]
        losers = [value for value in pnl if value < 0]
        gross_profit = sum(winners)
        gross_loss = abs(sum(losers))
        cumulative = np.cumsum([self.initial_capital] + pnl)
        peak = np.maximum.accumulate(cumulative)
        drawdown = (peak - cumulative) / peak * 100 if len(peak) else np.array([0.0])
        total_charges = sum(trade.charges for trade in self.trades)
        total_pnl = sum(pnl)
        final_capital = self.initial_capital + total_pnl
        return {
            "strategy": STRATEGY_NAME,
            "total_trades": len(self.trades),
            "winning_trades": len(winners),
            "losing_trades": len(losers),
            "open_positions": len(self.unclosed),
            "win_rate_pct": round(100 * len(winners) / len(pnl), 2) if pnl else 0.0,
            "total_pnl": round(total_pnl, 2),
            "total_charges": round(total_charges, 2),
            "initial_capital": self.initial_capital,
            "final_capital": round(final_capital, 2),
            "return_pct": round((final_capital - self.initial_capital) / self.initial_capital * 100, 2),
            "max_drawdown_pct": round(float(np.max(drawdown)), 2),
            "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss else ("inf" if gross_profit else 0.0),
        }


class NoOpportunity(ValueError):
    pass


def _ist_timestamp(value) -> datetime:
    timestamp = pd.Timestamp(value)
    if timestamp.tz is None:
        timestamp = timestamp.tz_localize(IST_TIMEZONE)
    else:
        timestamp = timestamp.tz_convert(IST_TIMEZONE)
    return timestamp.to_pydatetime()


def _rename_alias(frame: pd.DataFrame, canonical: str, aliases: Iterable[str]) -> pd.DataFrame:
    if canonical in frame.columns:
        return frame
    for alias in aliases:
        if alias in frame.columns:
            return frame.rename(columns={alias: canonical})
    return frame


def _pivot_long_frame(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"timestamp", "expiry", "strike", "option_type", "oi"}
    if not required.issubset(frame.columns):
        raise ValueError(f"long chain requires columns: {sorted(required)}")
    rows = []
    group_columns = ["timestamp", "expiry", "strike"]
    for keys, group in frame.groupby(group_columns, dropna=False):
        timestamp, expiry, strike = keys
        row = {
            "timestamp": timestamp,
            "expiry": expiry,
            "strike": strike,
        }
        for column in ("symbol", "spot", "future", "lot_size"):
            if column in group.columns:
                values = group[column].dropna().unique()
                if len(values) > 1:
                    raise ValueError(f"inconsistent {column} for {keys}")
                row[column] = values[0] if len(values) else np.nan
        for option_type in ("CE", "PE"):
            leg = group[group["option_type"].astype(str).str.upper() == option_type]
            if len(leg) > 1:
                raise ValueError(f"duplicate {option_type} quote for {keys}")
            prefix = option_type.lower()
            if leg.empty:
                row[f"{prefix}_oi"] = np.nan
                row[f"{prefix}_bid"] = np.nan
                row[f"{prefix}_ask"] = np.nan
                row[f"{prefix}_last"] = np.nan
                continue
            quote = leg.iloc[0]
            row[f"{prefix}_oi"] = quote["oi"]
            row[f"{prefix}_bid"] = quote.get("bid", np.nan)
            row[f"{prefix}_ask"] = quote.get("ask", np.nan)
            row[f"{prefix}_last"] = quote.get("last", np.nan)
        rows.append(row)
    return pd.DataFrame(rows)


def normalize_chain(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        raise ValueError("empty option chain")
    df = frame.copy()
    if "option_type" in df.columns and "ce_oi" not in df.columns:
        df = _pivot_long_frame(df)
    aliases = {
        "expiry": ["expiry_date"],
        "spot": ["underlying", "underlying_price"],
        "future": ["forward", "future_price"],
        "ce_last": ["ce_last_price", "ce_ltp"],
        "pe_last": ["pe_last_price", "pe_ltp"],
    }
    for canonical, alias_names in aliases.items():
        df = _rename_alias(df, canonical, alias_names)
    if "strike" not in df.columns or "ce_oi" not in df.columns or "pe_oi" not in df.columns:
        raise ValueError("chain requires strike, ce_oi and pe_oi")
    for column in ("strike", "ce_oi", "pe_oi"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    if df[["strike", "ce_oi", "pe_oi"]].isna().any().any():
        raise ValueError("missing strike or OI values")
    if (df[["strike", "ce_oi", "pe_oi"]] < 0).any().any():
        raise ValueError("negative strike or OI values")
    for column in ("ce_bid", "ce_ask", "ce_last", "pe_bid", "pe_ask", "pe_last", "spot", "future", "lot_size"):
        if column not in df.columns:
            df[column] = np.nan
        else:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    return df


def nearest_listed_strike(strikes: Iterable[float], reference: float) -> float:
    values = sorted({float(value) for value in strikes})
    if not values:
        raise ValueError("no listed strikes")
    return min(values, key=lambda value: (abs(value - reference), value))


def calculate_max_pain(
    frame: pd.DataFrame,
    atm_reference: float,
    window: int = 12,
    reference_name: Optional[str] = None,
) -> PainResult:
    if window < 0:
        raise ValueError("window cannot be negative")
    df = normalize_chain(frame)
    strikes = sorted(float(value) for value in df["strike"].unique())
    atm = nearest_listed_strike(strikes, float(atm_reference))
    atm_index = strikes.index(atm)
    candidates = strikes[max(0, atm_index - window):atm_index + window + 1]
    strike_values = df["strike"].to_numpy(dtype=float)
    ce_oi = df["ce_oi"].to_numpy(dtype=float)
    pe_oi = df["pe_oi"].to_numpy(dtype=float)
    best_strike = None
    best_pain = float("inf")
    for candidate in candidates:
        pain = float(
            np.sum(ce_oi * np.maximum(candidate - strike_values, 0))
            + np.sum(pe_oi * np.maximum(strike_values - candidate, 0))
        )
        if pain < best_pain:
            best_pain = pain
            best_strike = candidate
    inferred_reference = "future" if df["future"].notna().any() else "spot_fallback"
    return PainResult(
        atm_reference=reference_name or inferred_reference,
        atm_reference_price=float(atm_reference),
        atm_strike=atm,
        window_start=candidates[0],
        window_end=candidates[-1],
        max_pain_strike=float(best_strike),
        max_pain_value=best_pain,
    )


def _validate_snapshot(frame: pd.DataFrame, metadata: OfficialMetadata) -> tuple[pd.DataFrame, datetime]:
    df = normalize_chain(frame)
    if "timestamp" not in df.columns or "expiry" not in df.columns:
        raise ValueError("snapshot requires timestamp and expiry")
    if df["timestamp"].nunique() != 1 or df["expiry"].nunique() != 1:
        raise ValueError("entry snapshot must contain one timestamp and one expiry")
    timestamp = _ist_timestamp(df["timestamp"].iloc[0])
    expiry = pd.Timestamp(df["expiry"].iloc[0]).date()
    if expiry != metadata.expiry:
        raise ValueError("snapshot expiry does not match official metadata")
    if "symbol" in df.columns and set(df["symbol"].dropna().astype(str).str.upper()) != {metadata.symbol}:
        raise NoOpportunity("snapshot symbol is not NIFTY")
    if timestamp.time() != ENTRY_TIME or timestamp.microsecond:
        raise NoOpportunity("entry must be exactly 15:00:00 IST")
    days_to_expiry = (expiry - timestamp.date()).days
    if not 3 <= days_to_expiry <= 15:
        raise NoOpportunity("entry must be 3–15 calendar days before monthly expiry")
    listed = set(metadata.listed_strikes)
    actual = {float(value) for value in df["strike"].unique()}
    if actual != listed:
        raise NoOpportunity("snapshot does not match the official listed chain")
    if df["strike"].duplicated().any():
        raise NoOpportunity("duplicate strike rows")
    if "lot_size" in df.columns and df["lot_size"].notna().any():
        values = set(df["lot_size"].dropna().astype(int))
        if values != {metadata.lot_size}:
            raise NoOpportunity("snapshot lot size does not match official metadata")
    return df, timestamp


def _atm_reference(df: pd.DataFrame) -> tuple[str, float]:
    future_values = df["future"].dropna() if "future" in df.columns else pd.Series(dtype=float)
    if not future_values.empty and float(future_values.iloc[0]) > 0:
        return "future", float(future_values.iloc[0])
    spot_values = df["spot"].dropna() if "spot" in df.columns else pd.Series(dtype=float)
    if not spot_values.empty and float(spot_values.iloc[0]) > 0:
        return "spot_fallback", float(spot_values.iloc[0])
    raise NoOpportunity("neither future nor spot ATM reference is available")


def evaluate_snapshot(
    frame: pd.DataFrame,
    metadata: OfficialMetadata,
    entry_price_column: str = "ce_bid",
) -> Opportunity:
    df, timestamp = _validate_snapshot(frame, metadata)
    reference_name, reference_price = _atm_reference(df)
    pain = calculate_max_pain(df, reference_price, window=12, reference_name=reference_name)
    target = pain.max_pain_strike * 1.05
    eligible = [strike for strike in metadata.listed_strikes if strike >= target]
    if not eligible:
        raise NoOpportunity("no CE strike at or above max pain × 1.05")
    sell_strike = eligible[0]
    rows = df[df["strike"] == sell_strike]
    if rows.empty or entry_price_column not in rows.columns:
        raise NoOpportunity("selected CE quote is missing")
    entry_price = float(rows.iloc[0][entry_price_column])
    if not np.isfinite(entry_price) or entry_price <= 0:
        raise NoOpportunity("selected CE entry quote is missing or invalid")
    quantity = metadata.lot_size
    gross_credit = entry_price * quantity
    cost_model = IndianCostModel(product=ProductType.NRML)
    entry_cost = cost_model.calculate(
        segment=Segment.INDEX_OPTIONS,
        side="sell",
        price=entry_price,
        quantity=quantity,
    ).total
    return Opportunity(
        symbol=metadata.symbol,
        expiry=metadata.expiry,
        entry_time=timestamp,
        lot_size=quantity,
        atm_reference=reference_name,
        atm_reference_price=reference_price,
        atm_strike=pain.atm_strike,
        window_start=pain.window_start,
        window_end=pain.window_end,
        max_pain_strike=pain.max_pain_strike,
        max_pain_value=pain.max_pain_value,
        target_strike=target,
        sell_strike=sell_strike,
        entry_price=entry_price,
        gross_entry_credit=gross_credit,
        entry_cost=entry_cost,
        net_entry_credit=gross_credit - entry_cost,
    )


def _metadata_map(metadata: Mapping[date, OfficialMetadata] | Iterable[OfficialMetadata] | OfficialMetadata) -> dict[date, OfficialMetadata]:
    if isinstance(metadata, OfficialMetadata):
        return {metadata.expiry: metadata}
    if isinstance(metadata, Mapping):
        return metadata
    return {item.expiry: item for item in metadata}


def scan_snapshots(
    frames: Iterable[pd.DataFrame],
    metadata: Mapping[date, OfficialMetadata] | Iterable[OfficialMetadata] | OfficialMetadata,
) -> ScanResult:
    metadata_map = _metadata_map(metadata)
    result = ScanResult()
    for frame in frames:
        try:
            normalized = normalize_chain(frame)
            if "expiry" not in normalized.columns or normalized["expiry"].nunique() != 1:
                raise ValueError("snapshot must have one expiry")
            expiry = pd.Timestamp(normalized["expiry"].iloc[0]).date()
            if expiry not in metadata_map:
                raise ValueError("official monthly metadata is required")
            result.opportunities.append(evaluate_snapshot(frame, metadata_map[expiry]))
        except (ValueError, TypeError, KeyError) as error:
            result.rejected.append({"reason": str(error)})
    result.opportunities.sort(
        key=lambda item: (-item.net_entry_credit, item.expiry, item.sell_strike, item.entry_time)
    )
    return result


def best_daily_opportunities(opportunities: Iterable[Opportunity]) -> list[Opportunity]:
    def rank(item: Opportunity):
        return (-item.net_entry_credit, item.entry_date, item.expiry, item.sell_strike, item.entry_time)

    best = {}
    for opportunity in opportunities:
        current = best.get(opportunity.entry_date)
        if current is None or rank(opportunity) < rank(current):
            best[opportunity.entry_date] = opportunity
    return sorted(best.values(), key=rank)


def _exit_quote(
    frames: Iterable[pd.DataFrame],
    metadata: OfficialMetadata,
    strike: float,
    exit_price_column: str,
) -> Optional[tuple[datetime, float]]:
    candidates = []
    for frame in frames:
        df = normalize_chain(frame)
        if "timestamp" not in df.columns or "expiry" not in df.columns:
            continue
        df = df[df["expiry"].map(lambda value: pd.Timestamp(value).date()) == metadata.expiry]
        df = df[df["strike"] == strike]
        if df.empty:
            continue
        if "lot_size" in df.columns and df["lot_size"].notna().any():
            if set(df["lot_size"].dropna().astype(int)) != {metadata.lot_size}:
                continue
        for _, row in df.iterrows():
            timestamp = _ist_timestamp(row["timestamp"])
            if timestamp.date() != metadata.expiry:
                continue
            cutoff = datetime.combine(metadata.expiry, EXIT_TIME, tzinfo=ZoneInfo(IST_TIMEZONE))
            if timestamp <= cutoff or exit_price_column not in row or pd.isna(row[exit_price_column]):
                continue
            price = float(row[exit_price_column])
            if np.isfinite(price) and price > 0:
                candidates.append((timestamp, price))
    if not candidates:
        return None
    return min(candidates, key=lambda item: item[0])


def backtest(
    entry_frames: Iterable[pd.DataFrame],
    exit_frames: Iterable[pd.DataFrame],
    metadata: Mapping[date, OfficialMetadata] | Iterable[OfficialMetadata] | OfficialMetadata,
    initial_capital: float = 100000.0,
    daily_only: bool = True,
) -> BacktestResult:
    metadata_map = _metadata_map(metadata)
    entry_frames = list(entry_frames)
    exit_frames = list(exit_frames)
    scan = scan_snapshots(entry_frames, metadata_map)
    opportunities = best_daily_opportunities(scan.opportunities) if daily_only else scan.opportunities
    result = BacktestResult(initial_capital=initial_capital)
    cost_model = IndianCostModel(product=ProductType.NRML)
    for opportunity in opportunities:
        quote = _exit_quote(exit_frames, metadata_map[opportunity.expiry], opportunity.sell_strike, "ce_ask")
        if quote is None:
            result.unclosed.append(opportunity)
            continue
        exit_time, exit_price = quote
        quantity = opportunity.lot_size
        gross_pnl = (opportunity.entry_price - exit_price) * quantity
        entry_cost = cost_model.calculate(
            segment=Segment.INDEX_OPTIONS,
            side="sell",
            price=opportunity.entry_price,
            quantity=quantity,
        ).total
        exit_cost = cost_model.calculate(
            segment=Segment.INDEX_OPTIONS,
            side="buy",
            price=exit_price,
            quantity=quantity,
        ).total
        charges = entry_cost + exit_cost
        result.trades.append(
            Trade(
                opportunity=opportunity,
                exit_time=exit_time,
                exit_price=exit_price,
                gross_pnl=gross_pnl,
                charges=charges,
                net_pnl=gross_pnl - charges,
            )
        )
    result.trades.sort(key=lambda trade: trade.exit_time)
    return result


def load_metadata_csv(path: str | Path) -> dict[date, OfficialMetadata]:
    frame = pd.read_csv(path)
    required = {"expiry", "contract_type", "lot_size", "listed_strikes"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"metadata missing columns: {sorted(missing)}")
    metadata = [OfficialMetadata.from_row(row) for _, row in frame.iterrows()]
    return {item.expiry: item for item in metadata}


def load_chain_csv(path: str | Path) -> list[pd.DataFrame]:
    path = Path(path)
    files = sorted(path.glob("*.csv")) if path.is_dir() else [path]
    if not files:
        raise ValueError(f"no CSV files found at {path}")
    return [pd.read_csv(file) for file in files]


def list_strategies() -> list[str]:
    return [STRATEGY_NAME]

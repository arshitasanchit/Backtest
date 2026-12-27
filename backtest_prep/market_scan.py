from dataclasses import asdict, dataclass
from math import isfinite


@dataclass(frozen=True)
class ScanFilters:
    min_volume: float = 0
    min_oi: float = 0
    max_spread_pct: float | None = None
    max_capital: float | None = None
    require_quotes: bool = False
    allow_open_ended: bool = False


def _number(row, key, default=None):
    value = row.get(key, default)
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def _candidate_id(row):
    if row.get("id") is not None:
        return str(row["id"])
    return "|".join(
        str(row.get(key, "?"))
        for key in ("underlying", "expiry", "strike", "option_type", "side")
    )


def evaluate_candidate(candidate, filters=ScanFilters()):
    row = dict(candidate)
    reasons = []
    premium = _number(row, "premium")
    lot_size = _number(row, "lot_size")
    strike = _number(row, "strike")
    volume = _number(row, "volume")
    oi = _number(row, "oi")
    costs = _number(row, "costs", 0)
    gross_pnl = _number(row, "gross_pnl")
    net_pnl = _number(row, "net_pnl")
    max_drawdown = _number(row, "max_drawdown")
    margin_required = _number(row, "margin_required")
    explicit_max_loss = _number(row, "max_loss")
    side = str(row.get("side", "")).lower()

    if not row.get("underlying"):
        reasons.append("underlying_missing")
    if not row.get("expiry"):
        reasons.append("expiry_missing")
    if strike is None or strike <= 0:
        reasons.append("invalid_strike")
    if row.get("option_type") not in {"CE", "PE"}:
        reasons.append("invalid_option_type")
    if side not in {"buy", "sell"}:
        reasons.append("invalid_side")
    if premium is None or premium < 0:
        reasons.append("invalid_premium")
    if lot_size is None or lot_size <= 0 or not lot_size.is_integer():
        reasons.append("invalid_lot_size")
    if costs is None or costs < 0:
        reasons.append("invalid_costs")
    if volume is None or volume < 0:
        reasons.append("invalid_volume")
    if oi is None or oi < 0:
        reasons.append("invalid_oi")
    if max_drawdown is None or max_drawdown < 0:
        reasons.append("drawdown_missing")
    if net_pnl is None and gross_pnl is not None and costs is not None:
        net_pnl = gross_pnl - costs
    if net_pnl is None:
        reasons.append("pnl_missing")

    bid = _number(row, "bid")
    ask = _number(row, "ask")
    spread_pct = None
    if bid is not None and ask is not None:
        mid = (bid + ask) / 2
        if bid < 0 or ask < bid or mid <= 0:
            reasons.append("invalid_quotes")
        else:
            spread_pct = 100 * (ask - bid) / mid
    elif filters.require_quotes:
        reasons.append("quotes_missing")

    if volume is not None and volume < filters.min_volume:
        reasons.append("volume_below_minimum")
    if oi is not None and oi < filters.min_oi:
        reasons.append("oi_below_minimum")
    if filters.max_spread_pct is not None and (
        spread_pct is None or spread_pct > filters.max_spread_pct
    ):
        reasons.append("spread_above_maximum")

    capital_required = None
    max_loss = None
    loss_risk = None
    if side == "buy" and premium is not None and lot_size is not None and costs is not None:
        capital_required = premium * lot_size + costs
        max_loss = capital_required
        loss_risk = "premium_plus_costs"
    elif side == "sell":
        if margin_required is None or margin_required <= 0 or costs is None:
            reasons.append("margin_missing")
        else:
            capital_required = margin_required + costs
        if explicit_max_loss is not None and explicit_max_loss >= 0:
            max_loss = explicit_max_loss
            loss_risk = "defined_by_input"
        else:
            loss_risk = "open_ended"
            if not filters.allow_open_ended:
                reasons.append("open_ended_risk_not_allowed")

    if filters.max_capital is not None and capital_required is not None and capital_required > filters.max_capital:
        reasons.append("capital_above_maximum")
    if net_pnl is not None and net_pnl <= 0:
        reasons.append("non_positive_pnl")

    if capital_required is not None and capital_required > 0 and net_pnl is not None:
        capital_efficiency_pct = 100 * net_pnl / capital_required
    else:
        capital_efficiency_pct = None

    row.update({
        "id": _candidate_id(row),
        "side": side,
        "capital_required": capital_required,
        "max_loss": max_loss,
        "loss_risk": loss_risk,
        "capital_efficiency_pct": capital_efficiency_pct,
        "spread_pct": spread_pct,
        "eligible": not reasons,
        "exclusion_reasons": reasons,
    })
    return row


def rank_candidates(candidates, filters=ScanFilters()):
    evaluated = [evaluate_candidate(candidate, filters) for candidate in candidates]
    eligible = [row for row in evaluated if row["eligible"]]
    eligible.sort(
        key=lambda row: (
            -row["capital_efficiency_pct"],
            row["max_drawdown"],
            row["capital_required"],
            row["id"],
        )
    )
    for rank, row in enumerate(eligible, 1):
        row["rank"] = rank
    excluded = [row for row in evaluated if not row["eligible"]]
    excluded.sort(key=lambda row: (row["id"], row["exclusion_reasons"]))
    return {
        "ranking": eligible,
        "excluded": excluded,
        "filters": asdict(filters),
        "assumptions": [
            "Ranking uses historical net P&L per unit of capital; it is not a forecast.",
            "Candidates require positive net P&L and a known maximum drawdown.",
            "Open-ended selling is excluded unless explicitly allowed.",
            "Liquidity and quote filters must be configured for the instrument universe.",
            "No real market data is read by this module.",
        ],
    }

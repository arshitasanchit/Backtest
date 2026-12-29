"""Multi-leg options payoff analysis.

Adapted from HKUDS/Vibe-Trading (agent/backtest/options_payoff.py).
Provides deterministic payoff and scenario math for multi-leg option
strategies — exact breakevens, max profit/loss, net premium.

This keeps breakevens and finite extrema correct even when a chart grid
omits one or more strikes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from financial_math import black_scholes_greeks

_BREAKEVEN_TOLERANCE = 1e-9


@dataclass(frozen=True)
class PayoffLeg:
    """One European option leg in a payoff calculation.

    Attributes:
        option_type: "call" or "put".
        strike: Positive strike price.
        qty: Signed contract quantity; positive is long, negative is short.
        premium: Optional per-share entry premium. When omitted, Black-Scholes
            pricing is used at the supplied entry conditions.
    """
    option_type: str
    strike: float
    qty: int
    premium: Optional[float] = None


@dataclass(frozen=True)
class PayoffReport:
    """Expiry payoff curve and analytic strategy summary."""
    spot_grid: np.ndarray
    payoff: np.ndarray
    net_premium: float
    entry_commission: float
    entry_cost: float
    breakevens: list[float]
    breakeven_intervals: list[tuple[float, Optional[float]]]
    max_profit: float
    max_loss: float
    profit_unbounded: bool
    loss_unbounded: bool

    def summary(self) -> dict:
        return {
            "net_premium": round(self.net_premium, 2),
            "entry_cost": round(self.entry_cost, 2),
            "breakevens": [round(b, 2) for b in self.breakevens],
            "max_profit": round(self.max_profit, 2) if np.isfinite(self.max_profit) else "Unlimited",
            "max_loss": round(self.max_loss, 2) if np.isfinite(self.max_loss) else "Unlimited",
            "profit_unbounded": self.profit_unbounded,
            "loss_unbounded": self.loss_unbounded,
        }


def _intrinsic(option_type: str, spots: np.ndarray, strike: float) -> np.ndarray:
    """Vectorized intrinsic values for one option leg."""
    if option_type == "call":
        return np.maximum(spots - strike, 0.0)
    return np.maximum(strike - spots, 0.0)


def _validate_legs(legs: list[PayoffLeg]) -> None:
    if not legs:
        raise ValueError("at least one leg is required")
    for i, leg in enumerate(legs):
        if leg.option_type not in ("call", "put"):
            raise ValueError(f"legs[{i}].option_type must be 'call' or 'put'")
        if not np.isfinite(leg.strike) or leg.strike <= 0:
            raise ValueError(f"legs[{i}].strike must be positive and finite")
        if leg.qty == 0:
            raise ValueError(f"legs[{i}].qty must be non-zero")
        if leg.premium is not None and (not np.isfinite(leg.premium) or leg.premium < 0):
            raise ValueError(f"legs[{i}].premium must be non-negative and finite")


def _leg_premiums(
    legs: list[PayoffLeg],
    entry_spot: float,
    time_to_expiry: float,
    rate: float,
    iv: float,
) -> np.ndarray:
    """Resolve explicit or Black-Scholes entry premiums for every leg."""
    premiums = np.zeros(len(legs))
    for i, leg in enumerate(legs):
        if leg.premium is not None:
            premiums[i] = leg.premium
        else:
            greeks = black_scholes_greeks(
                S=entry_spot, K=leg.strike, T=time_to_expiry,
                r=rate, sigma=iv, option_type=leg.option_type,
            )
            premiums[i] = greeks["price"]
    return premiums


def compute_payoff(
    legs: list[PayoffLeg],
    entry_spot: float,
    time_to_expiry: float = 0.01,
    rate: float = 0.065,
    iv: float = 0.15,
    multiplier: int = 1,
    commission_rate: float = 0.0,
    spot_grid: Optional[np.ndarray] = None,
) -> PayoffReport:
    """Compute expiry payoff for a multi-leg option strategy.

    Args:
        legs: List of PayoffLeg defining the strategy
        entry_spot: Current underlying price
        time_to_expiry: Time to expiry in years
        rate: Risk-free rate
        iv: Implied volatility
        multiplier: Contract multiplier (lot size)
        commission_rate: Commission as fraction of premium
        spot_grid: Optional spot prices for payoff curve

    Returns:
        PayoffReport with payoff curve, breakevens, max profit/loss
    """
    _validate_legs(legs)

    if spot_grid is None:
        # Default grid: ±30% around entry spot
        spot_grid = np.linspace(entry_spot * 0.7, entry_spot * 1.3, 200)
    else:
        spot_grid = np.asarray(spot_grid, dtype=float)

    # Resolve premiums
    premiums = _leg_premiums(legs, entry_spot, time_to_expiry, rate, iv)

    # Net premium (positive = debit paid, negative = credit received)
    net_premium_per_share = float(np.sum([leg.qty * p for leg, p in zip(legs, premiums)]))
    net_premium = net_premium_per_share * multiplier

    # Entry commission
    entry_commission = abs(net_premium) * commission_rate
    entry_cost = net_premium + entry_commission

    # Compute payoff at each spot
    payoff = np.zeros(len(spot_grid))
    for leg, premium in zip(legs, premiums):
        intrinsic = _intrinsic(leg.option_type, spot_grid, leg.strike)
        leg_pnl = (intrinsic - premium) * leg.qty * multiplier
        payoff += leg_pnl

    # Subtract entry commission from all payoffs
    payoff -= entry_commission

    # Find breakevens (where payoff crosses zero)
    breakevens = _find_breakevens(spot_grid, payoff)
    breakeven_intervals = _find_breakeven_intervals(spot_grid, payoff)

    # Max profit / loss (analytic)
    max_profit = float(np.max(payoff))
    max_loss = float(np.min(payoff))

    # Check if unbounded (right tail)
    right_tail_slope = _right_tail_slope(legs)
    profit_unbounded = right_tail_slope > 0
    loss_unbounded = right_tail_slope < 0

    if profit_unbounded:
        max_profit = float("inf")
    if loss_unbounded:
        max_loss = float("-inf")

    return PayoffReport(
        spot_grid=spot_grid,
        payoff=payoff,
        net_premium=net_premium,
        entry_commission=entry_commission,
        entry_cost=entry_cost,
        breakevens=breakevens,
        breakeven_intervals=breakeven_intervals,
        max_profit=max_profit,
        max_loss=max_loss,
        profit_unbounded=profit_unbounded,
        loss_unbounded=loss_unbounded,
    )


def _find_breakevens(spots: np.ndarray, payoff: np.ndarray) -> list[float]:
    """Find isolated breakeven points where payoff crosses zero."""
    breakevens = []
    for i in range(len(spots) - 1):
        p1, p2 = payoff[i], payoff[i + 1]
        if p1 == 0:
            breakevens.append(float(spots[i]))
        elif p1 * p2 < 0:
            # Linear interpolation
            t = abs(p1) / (abs(p1) + abs(p2))
            be = spots[i] + t * (spots[i + 1] - spots[i])
            breakevens.append(float(be))
    if payoff[-1] == 0:
        breakevens.append(float(spots[-1]))
    # Deduplicate
    return sorted(set(round(b, 6) for b in breakevens))


def _find_breakeven_intervals(
    spots: np.ndarray, payoff: np.ndarray
) -> list[tuple[float, Optional[float]]]:
    """Find continuous intervals where payoff is exactly zero."""
    intervals = []
    in_zero = False
    start = None
    for i, p in enumerate(payoff):
        if abs(p) < _BREAKEVEN_TOLERANCE:
            if not in_zero:
                in_zero = True
                start = spots[i]
        else:
            if in_zero:
                intervals.append((float(start), float(spots[i - 1])))
                in_zero = False
    if in_zero:
        intervals.append((float(start), None))  # Flat zero right tail
    return intervals


def _right_tail_slope(legs: list[PayoffLeg]) -> float:
    """Compute the slope of the payoff as spot → infinity.

    For calls: slope contribution = qty (long call) or -qty... 
    Actually: as S→∞, call intrinsic = S - K, put intrinsic = 0.
    So slope = sum of qty for call legs.
    """
    slope = 0
    for leg in legs:
        if leg.option_type == "call":
            slope += leg.qty
    return slope


# ---------------------------------------------------------------------------
# Strategy-specific payoff helpers
# ---------------------------------------------------------------------------

def jade_lizard_payoff(
    atm_strike: float,
    entry_spot: float,
    strike_interval: float = 100,
    put_offset: int = 3,
    call_offset1: int = 2,
    call_offset2: int = 4,
    put_premium: Optional[float] = None,
    call_short_premium: Optional[float] = None,
    call_long_premium: Optional[float] = None,
    lot_size: int = 25,
    **kwargs,
) -> PayoffReport:
    """Compute Jade Lizard payoff.

    Legs:
    - SELL OTM Put (ATM - put_offset * interval)
    - SELL OTM Call (ATM + call_offset1 * interval)
    - BUY further OTM Call (ATM + call_offset2 * interval)
    """
    put_strike = atm_strike - put_offset * strike_interval
    call_short = atm_strike + call_offset1 * strike_interval
    call_long = atm_strike + call_offset2 * strike_interval

    legs = [
        PayoffLeg("put", put_strike, -lot_size, put_premium),      # SELL put
        PayoffLeg("call", call_short, -lot_size, call_short_premium),  # SELL call
        PayoffLeg("call", call_long, lot_size, call_long_premium),     # BUY call
    ]
    return compute_payoff(legs, entry_spot, multiplier=1, **kwargs)


def iron_condor_payoff(
    atm_strike: float,
    entry_spot: float,
    strike_interval: float = 100,
    width: int = 5,
    lot_size: int = 25,
    **kwargs,
) -> PayoffReport:
    """Compute Iron Condor payoff.

    Legs:
    - SELL OTM Put spread (ATM - width, ATM - width*2)
    - SELL OTM Call spread (ATM + width, ATM + width*2)
    """
    put_short = atm_strike - width * strike_interval
    put_long = atm_strike - width * 2 * strike_interval
    call_short = atm_strike + width * strike_interval
    call_long = atm_strike + width * 2 * strike_interval

    legs = [
        PayoffLeg("put", put_short, -lot_size, None),   # SELL put
        PayoffLeg("put", put_long, lot_size, None),      # BUY put (hedge)
        PayoffLeg("call", call_short, -lot_size, None),  # SELL call
        PayoffLeg("call", call_long, lot_size, None),    # BUY call (hedge)
    ]
    return compute_payoff(legs, entry_spot, multiplier=1, **kwargs)


def straddle_payoff(
    atm_strike: float,
    entry_spot: float,
    lot_size: int = 25,
    **kwargs,
) -> PayoffReport:
    """Compute long straddle payoff (BUY ATM call + BUY ATM put)."""
    legs = [
        PayoffLeg("call", atm_strike, lot_size, None),
        PayoffLeg("put", atm_strike, lot_size, None),
    ]
    return compute_payoff(legs, entry_spot, multiplier=1, **kwargs)

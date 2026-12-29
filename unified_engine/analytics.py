"""Advanced options analytics.

Inspired by Indian-Option-MCP and india-s-best-option-hub:
- Open Interest analysis (CE/PE OI, OI change)
- Put-Call Ratio (PCR)
- Max Pain calculation
- Put-Call OI ratio
- GEX (Gamma Exposure) approximation
- IV skew analysis
- Support/Resistance from OI concentrations
"""
from dataclasses import dataclass, field
from typing import Optional
import pandas as pd
import numpy as np

from financial_math import black_scholes_greeks, implied_volatility


@dataclass
class OptionChainAnalytics:
    """Analytics derived from an option chain."""
    symbol: str
    underlying_price: float
    total_ce_oi: int = 0
    total_pe_oi: int = 0
    pcr: float = 0.0  # Put-Call Ratio (OI based)
    max_pain_strike: float = 0.0
    support_strike: float = 0.0  # Highest PE OI
    resistance_strike: float = 0.0  # Highest CE OI
    atm_strike: float = 0.0
    iv_atm: float = 0.0
    iv_skew: float = 0.0  # (IV_PE_OTM - IV_CE_OTM) / 2
    data: pd.DataFrame = field(default_factory=pd.DataFrame)

    def summary(self) -> dict:
        return {
            "symbol": self.symbol,
            "underlying_price": self.underlying_price,
            "atm_strike": self.atm_strike,
            "pcr": round(self.pcr, 3),
            "max_pain": self.max_pain_strike,
            "support": self.support_strike,
            "resistance": self.resistance_strike,
            "total_ce_oi": self.total_ce_oi,
            "total_pe_oi": self.total_pe_oi,
            "iv_atm": round(self.iv_atm, 2),
            "iv_skew": round(self.iv_skew, 2),
        }


def analyze_option_chain(chain) -> OptionChainAnalytics:
    """Analyze an OptionChainData object and compute derived metrics.

    Args:
        chain: OptionChainData from any data source

    Returns:
        OptionChainAnalytics with computed metrics
    """
    df = chain.to_dataframe()
    if df.empty:
        return OptionChainAnalytics(
            symbol=chain.symbol,
            underlying_price=chain.underlying_price,
        )

    analytics = OptionChainAnalytics(
        symbol=chain.symbol,
        underlying_price=chain.underlying_price,
        data=df,
    )

    # Total OI
    analytics.total_ce_oi = int(df["ce_oi"].sum()) if "ce_oi" in df else 0
    analytics.total_pe_oi = int(df["pe_oi"].sum()) if "pe_oi" in df else 0

    # PCR (Put-Call Ratio based on OI)
    if analytics.total_ce_oi > 0:
        analytics.pcr = analytics.total_pe_oi / analytics.total_ce_oi

    # ATM strike (nearest to underlying price)
    if len(df) > 0 and chain.underlying_price > 0:
        analytics.atm_strike = float(
            df.iloc[(df["strike"] - chain.underlying_price).abs().argsort()[:1]]["strike"].iloc[0]
        )

    # Support: strike with highest PE OI
    if "pe_oi" in df and df["pe_oi"].sum() > 0:
        analytics.support_strike = float(df.loc[df["pe_oi"].idxmax(), "strike"])

    # Resistance: strike with highest CE OI
    if "ce_oi" in df and df["ce_oi"].sum() > 0:
        analytics.resistance_strike = float(df.loc[df["ce_oi"].idxmax(), "strike"])

    # Max Pain: strike where total option buyer loss is maximum
    analytics.max_pain_strike = _calculate_max_pain(df)

    # IV at ATM
    if "ce_iv" in df and analytics.atm_strike > 0:
        atm_row = df[df["strike"] == analytics.atm_strike]
        if not atm_row.empty:
            analytics.iv_atm = float(atm_row["ce_iv"].iloc[0])

    # IV skew: average OTM PE IV minus average OTM CE IV
    if chain.underlying_price > 0 and "ce_iv" in df and "pe_iv" in df:
        otm_ce = df[(df["strike"] > chain.underlying_price) & (df["ce_iv"] > 0)]
        otm_pe = df[(df["strike"] < chain.underlying_price) & (df["pe_iv"] > 0)]
        if not otm_ce.empty and not otm_pe.empty:
            analytics.iv_skew = (otm_pe["pe_iv"].mean() - otm_ce["ce_iv"].mean()) / 2

    return analytics


def _calculate_max_pain(df: pd.DataFrame) -> float:
    """Calculate max pain strike.

    Max pain is the strike price at which the greatest number of options
    expire worthless, causing maximum financial loss for option buyers.
    """
    if df.empty or "strike" not in df:
        return 0.0

    strikes = sorted(df["strike"].unique())
    if len(strikes) < 3:
        return float(strikes[len(strikes) // 2]) if strikes else 0.0

    max_pain = strikes[0]
    min_loss = float("inf")

    for target_strike in strikes:
        total_loss = 0.0
        for _, row in df.iterrows():
            strike = row["strike"]
            ce_ltp = row.get("ce_last_price", 0)
            pe_ltp = row.get("pe_last_price", 0)

            # Call loss: if target < strike, calls expire worthless for buyer
            if target_strike < strike:
                total_loss += ce_ltp * 1  # loss per unit
            # Put loss: if target > strike, puts expire worthless for buyer
            elif target_strike > strike:
                total_loss += pe_ltp * 1

        if total_loss < min_loss:
            min_loss = total_loss
            max_pain = strike

    return float(max_pain)


def calculate_gex_approximation(
    chain,
    risk_free_rate: float = 0.065,
) -> pd.DataFrame:
    """Approximate Gamma Exposure (GEX) per strike.

    GEX ≈ Gamma × OI × Underlying Price² × 100
    Positive GEX = market makers buy high/sell low (supportive)
    Negative GEX = market makers buy low/sell high (amplifies moves)

    Args:
        chain: OptionChainData
        risk_free_rate: Risk-free rate for Black-Scholes

    Returns:
        DataFrame with strike, ce_gex, pe_gex, net_gex columns
    """
    df = chain.to_dataframe()
    if df.empty:
        return df

    S = chain.underlying_price
    # Assume 7 days to expiry for approximation
    T = 7 / 365
    sigma = 0.15  # Assume 15% IV for approximation

    gex_rows = []
    for _, row in df.iterrows():
        K = row["strike"]
        ce_oi = row.get("ce_oi", 0)
        pe_oi = row.get("pe_oi", 0)

        ce_greeks = black_scholes_greeks(S, K, T, risk_free_rate, sigma, "call")
        pe_greeks = black_scholes_greeks(S, K, T, risk_free_rate, sigma, "put")

        ce_gex = ce_greeks["gamma"] * ce_oi * (S ** 2) * 100
        pe_gex = pe_greeks["gamma"] * pe_oi * (S ** 2) * 100

        gex_rows.append({
            "strike": K,
            "ce_gex": ce_gex,
            "pe_gex": pe_gex,
            "net_gex": ce_gex + pe_gex,
        })

    return pd.DataFrame(gex_rows)


def find_oi_levels(chain, top_n: int = 5) -> dict:
    """Find top OI concentration levels (potential support/resistance).

    Returns:
        dict with 'resistance' (top CE OI strikes) and 'support' (top PE OI strikes)
    """
    df = chain.to_dataframe()
    if df.empty:
        return {"resistance": [], "support": []}

    top_ce = df.nlargest(top_n, "ce_oi")[["strike", "ce_oi"]].to_dict("records")
    top_pe = df.nlargest(top_n, "pe_oi")[["strike", "pe_oi"]].to_dict("records")

    return {
        "resistance": [{"strike": r["strike"], "oi": r["ce_oi"]} for r in top_ce],
        "support": [{"strike": r["strike"], "oi": r["pe_oi"]} for r in top_pe],
    }

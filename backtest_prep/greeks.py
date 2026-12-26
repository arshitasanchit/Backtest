from dataclasses import replace
from datetime import date, datetime, time, timedelta
from math import erf, exp, log, sqrt

from .models import ChainSnapshot


def _norm_cdf(value: float) -> float:
    return 0.5 * (1 + erf(value / sqrt(2)))


def black_scholes_delta(
    spot: float,
    strike: float,
    expiry: str,
    timestamp: str,
    iv_percent: float | None,
    option_type: str,
    risk_free_rate: float = 0.065,
) -> float | None:
    if iv_percent is None or iv_percent <= 0 or spot <= 0 or strike <= 0:
        return None
    start = datetime.fromisoformat(timestamp)
    expiry_date = date.fromisoformat(expiry)
    expiry_datetime = datetime.combine(expiry_date, time(15, 30))
    if expiry_datetime <= start:
        expiry_datetime = start + timedelta(minutes=1)
    years = max((expiry_datetime - start).total_seconds() / (365 * 24 * 60 * 60), 1 / (365 * 24 * 60))
    volatility = iv_percent / 100 * sqrt(years)
    if volatility <= 0:
        return None
    d1 = (log(spot / strike) + (risk_free_rate + 0.5 * volatility * volatility) * years) / volatility
    call_delta = _norm_cdf(d1)
    return call_delta if option_type == "CE" else call_delta - 1


def attach_estimated_deltas(snapshot: ChainSnapshot, risk_free_rate: float = 0.065) -> ChainSnapshot:
    quotes = []
    for quote in snapshot.quotes:
        if quote.delta is None and quote.iv is not None:
            delta = black_scholes_delta(
                snapshot.spot,
                quote.strike,
                snapshot.expiry,
                snapshot.timestamp,
                quote.iv,
                quote.option_type,
                risk_free_rate,
            )
            if delta is not None:
                quote = replace(quote, delta=delta)
        quotes.append(quote)
    return replace(snapshot, quotes=tuple(quotes))

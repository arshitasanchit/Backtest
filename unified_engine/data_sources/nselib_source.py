"""Adapter for nselib (RuchiTanmay/nselib) - comprehensive NSE data library."""
import logging
from datetime import date, datetime
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class NselibSource(DataSource):
    """Data source using nselib library.

    Requires: pip install nselib
    """

    def __init__(self):
        try:
            from nselib.derivatives import derivative_data
            from nselib.indices import index_data
            self._derivatives = derivative_data
            self._indices = index_data
            self._available = True
        except ImportError:
            self._available = False
            log.warning("nselib not installed. Run: pip install nselib")

    @property
    def name(self) -> str:
        return "nselib"

    def _check(self):
        if not self._available:
            raise RuntimeError("nselib is not installed")

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        self._check()
        # nselib gets option chain for current expiry
        df = self._derivatives.get_nse_option_chain(symbol)
        if df is None or df.empty:
            raise ValueError(f"No option chain data for {symbol}")

        strikes = []
        for _, row in df.iterrows():
            strikes.append({
                "strike": float(row.get(" strikePrice", row.get("strikePrice", 0))),
                "ce": {
                    "last_price": float(row.get("CE_LTP", 0)),
                    "oi": int(row.get("CE_OI", 0)),
                    "volume": int(row.get("CE_Volume", 0)),
                    "iv": float(row.get("CE_IV", 0)),
                },
                "pe": {
                    "last_price": float(row.get("PE_LTP", 0)),
                    "oi": int(row.get("PE_OI", 0)),
                    "volume": int(row.get("PE_Volume", 0)),
                    "iv": float(row.get("PE_IV", 0)),
                },
            })

        return OptionChainData(
            symbol=symbol,
            expiry_date=expiry_date or "",
            underlying_price=float(df["underlyingValue"].iloc[0]) if "underlyingValue" in df else 0,
            timestamp=datetime.now(),
            strikes=strikes,
            raw=df.to_dict(),
        )

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        self._check()
        df = self._derivatives.get_historical_data(
            symbol=symbol,
            instrument_type="FUTIDX" if "NIFTY" in symbol.upper() else "FUTSTK",
            from_date=from_date.strftime("%d-%m-%Y"),
            to_date=to_date.strftime("%d-%m-%Y"),
        )
        if df is None or df.empty:
            raise ValueError(f"No historical data for {symbol}")
        return HistoricalData(symbol=symbol, timeframe=timeframe, data=df)

    def get_quote(self, symbol: str) -> dict:
        self._check()
        # nselib doesn't have a simple quote API, use option chain underlying value
        df = self._derivatives.get_nse_option_chain(symbol)
        if df is not None and not df.empty and "underlyingValue" in df:
            return {"symbol": symbol, "last_price": float(df["underlyingValue"].iloc[0])}
        return {"symbol": symbol, "last_price": 0}

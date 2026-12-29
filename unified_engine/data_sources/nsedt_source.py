"""Adapter for nsedt (pratik141/nsedt) - NSE data API."""
import logging
from datetime import date, datetime
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class NsedtSource(DataSource):
    """Data source using nsedt library.

    Requires: pip install nsedt
    """

    def __init__(self):
        try:
            from nsedt.derivatives import options as nsedt_options
            from nsedt import indices as nsedt_indices
            from nsedt import equity as nsedt_equity
            self._options = nsedt_options
            self._indices = nsedt_indices
            self._equity = nsedt_equity
            self._available = True
        except ImportError:
            self._available = False
            log.warning("nsedt not installed. Run: pip install nsedt")

    @property
    def name(self) -> str:
        return "nsedt"

    def _check(self):
        if not self._available:
            raise RuntimeError("nsedt is not installed")

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        self._check()
        df = self._options.get_option_chain(symbol, expiry_date, response_type="panda_df")
        if df is None or df.empty:
            raise ValueError(f"No option chain data for {symbol}")

        strikes = []
        # nsedt returns a flattened dataframe; group by strike
        for strike, group in df.groupby("strike_price") if "strike_price" in df.columns else []:
            ce_row = group[group["option_type"] == "CE"].iloc[0] if "option_type" in group else {}
            pe_row = group[group["option_type"] == "PE"].iloc[0] if "option_type" in group else {}
            strikes.append({
                "strike": float(strike),
                "ce": {
                    "last_price": float(ce_row.get("last_price", 0)),
                    "oi": int(ce_row.get("open_interest", 0)),
                    "volume": int(ce_row.get("total_volume", 0)),
                    "iv": float(ce_row.get("implied_volatility", 0)),
                },
                "pe": {
                    "last_price": float(pe_row.get("last_price", 0)),
                    "oi": int(pe_row.get("open_interest", 0)),
                    "volume": int(pe_row.get("total_volume", 0)),
                    "iv": float(pe_row.get("implied_volatility", 0)),
                },
            })

        underlying = float(df["underlying_value"].iloc[0]) if "underlying_value" in df.columns else 0
        return OptionChainData(
            symbol=symbol,
            expiry_date=expiry_date or "",
            underlying_price=underlying,
            timestamp=datetime.now(),
            strikes=strikes,
            raw=df.to_dict(),
        )

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        self._check()
        df = self._indices.get_historical_data(
            symbol=symbol,
            from_date=from_date.strftime("%d-%m-%Y"),
            to_date=to_date.strftime("%d-%m-%Y"),
        )
        if df is None or df.empty:
            raise ValueError(f"No historical data for {symbol}")
        return HistoricalData(symbol=symbol, timeframe=timeframe, data=df)

    def get_quote(self, symbol: str) -> dict:
        self._check()
        try:
            data = self._equity.get_quote(symbol)
            return data
        except Exception:
            return {"symbol": symbol, "last_price": 0}

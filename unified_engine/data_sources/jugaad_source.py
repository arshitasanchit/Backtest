"""Adapter for jugaad-data (jugaad-py/jugaad-data) - live + historical NSE/RBI data."""
import logging
from datetime import date, datetime
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class JugaadDataSource(DataSource):
    """Data source using jugaad-data library.

    Requires: pip install the local jugaad-data repo
    Features: Live quotes, historical data (stock_df, derivatives_df),
              option chain v3, market status, all indices
    """

    def __init__(self):
        try:
            from jugaad_data.nse.live import NSELive
            from jugaad_data.nse import history as nse_history
            self._live = NSELive()
            self._history = nse_history
            self._available = True
        except ImportError:
            self._available = False
            log.warning("jugaad-data not installed")
        except Exception as e:
            self._available = False
            log.warning(f"jugaad-data init failed: {e}")

    @property
    def name(self) -> str:
        return "jugaad-data"

    def _check(self):
        if not self._available:
            raise RuntimeError("jugaad-data is not available")

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        self._check()
        data = self._live.get_option_chain_v3(symbol)
        if not data:
            raise ValueError(f"No option chain data for {symbol}")

        strikes = []
        for row in data.get("data", []):
            strikes.append({
                "strike": float(row.get("strikePrice", 0)),
                "ce": {
                    "last_price": float(row.get("CE_LTP", 0)),
                    "oi": int(row.get("CE_OI", 0)),
                    "volume": int(row.get("CE_volume", 0)),
                    "iv": float(row.get("CE_IV", 0)),
                },
                "pe": {
                    "last_price": float(row.get("PE_LTP", 0)),
                    "oi": int(row.get("PE_OI", 0)),
                    "volume": int(row.get("PE_volume", 0)),
                    "iv": float(row.get("PE_IV", 0)),
                },
            })

        return OptionChainData(
            symbol=symbol,
            expiry_date=expiry_date or data.get("expiryDate", ""),
            underlying_price=float(data.get("underlyingValue", 0)),
            timestamp=datetime.now(),
            strikes=strikes,
            raw=data,
        )

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        self._check()
        # jugaad-data: use index_df for indices, stock_df for equities
        # NOTE: jugaad-data expects date objects, not strings
        is_index = any(x in symbol.upper() for x in ["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX", "INDIAVIX"])
        if is_index:
            df = self._history.index_df(
                symbol=symbol,
                from_date=from_date,
                to_date=to_date,
            )
        else:
            df = self._history.stock_df(
                symbol=symbol,
                from_date=from_date,
                to_date=to_date,
                series="EQ",
            )
        if df is None or df.empty:
            raise ValueError(f"No historical data for {symbol}")
        return HistoricalData(symbol=symbol, timeframe=timeframe, data=df)

    def get_quote(self, symbol: str) -> dict:
        self._check()
        try:
            return self._live.get_quote_equity(symbol)
        except Exception:
            return {"symbol": symbol, "last_price": 0}

    def get_market_status(self) -> dict:
        """Get NSE market open/close status."""
        self._check()
        return self._live.get_market_status()

    def get_all_indices(self) -> list:
        """Get all NSE indices with live prices."""
        self._check()
        try:
            return self._live.get_all_indices()
        except Exception:
            return []

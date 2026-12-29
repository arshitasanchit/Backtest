"""Adapter for NseIndiaApi (BennyThadikaran/NseIndiaApi) - NSE API with retry/cookie handling."""
import logging
from datetime import date, datetime
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class NseIndiaApiSource(DataSource):
    """Data source using NseIndiaApi library.

    Requires: pip install the local NseIndiaApi repo
    Features: Automatic cookie handling, retry logic, rate limiting,
              built-in max pain calculation, historical data fetchers
    """

    def __init__(self, download_folder: str = "/tmp/nse_downloads"):
        try:
            from nse import NSE
            self._nse = NSE(download_folder=download_folder)
            self._available = True
        except ImportError:
            self._available = False
            log.warning("NseIndiaApi not installed")
        except Exception as e:
            self._available = False
            log.warning(f"NseIndiaApi init failed: {e}")

    @property
    def name(self) -> str:
        return "NseIndiaApi"

    def _check(self):
        if not self._available:
            raise RuntimeError("NseIndiaApi is not available")

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        self._check()
        data = self._nse.option_chain(symbol=symbol)
        if not data:
            raise ValueError(f"No option chain data for {symbol}")

        records = data.get("records", {})
        underlying = float(records.get("underlyingValue", 0))
        expiries = records.get("expiryDates", [])
        current_expiry = expiry_date or (expiries[0] if expiries else "")

        strikes = []
        for row in records.get("data", []):
            ce = row.get("CE", {})
            pe = row.get("PE", {})
            strikes.append({
                "strike": float(row.get("strikePrice", 0)),
                "ce": {
                    "last_price": float(ce.get("lastPrice", 0)),
                    "oi": int(ce.get("openInterest", 0)),
                    "volume": int(ce.get("totalTradedVolume", 0)),
                    "iv": float(ce.get("impliedVolatility", 0)),
                    "bid": float(ce.get("buyPrice1", 0)),
                    "ask": float(ce.get("sellPrice1", 0)),
                },
                "pe": {
                    "last_price": float(pe.get("lastPrice", 0)),
                    "oi": int(pe.get("openInterest", 0)),
                    "volume": int(pe.get("totalTradedVolume", 0)),
                    "iv": float(pe.get("impliedVolatility", 0)),
                    "bid": float(pe.get("buyPrice1", 0)),
                    "ask": float(pe.get("sellPrice1", 0)),
                },
            })

        return OptionChainData(
            symbol=symbol,
            expiry_date=current_expiry,
            underlying_price=underlying,
            timestamp=datetime.now(),
            strikes=strikes,
            raw=data,
        )

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        self._check()
        # Use the correct method based on symbol type
        if "NIFTY" in symbol.upper() or "BANKNIFTY" in symbol.upper() or "FINNIFTY" in symbol.upper() or "SENSEX" in symbol.upper():
            data = self._nse.fetch_historical_index_data(
                index=symbol,
                from_date=from_date,
                to_date=to_date,
            )
        else:
            data = self._nse.fetch_equity_historical_data(
                symbol=symbol,
                series="eq",
                from_date=from_date,
                to_date=to_date,
            )
        if not data:
            raise ValueError(f"No historical data for {symbol}")
        df = pd.DataFrame(data)
        return HistoricalData(symbol=symbol, timeframe=timeframe, data=df)

    def get_quote(self, symbol: str) -> dict:
        self._check()
        try:
            if "NIFTY" in symbol.upper() or "BANKNIFTY" in symbol.upper() or "FINNIFTY" in symbol.upper():
                return self._nse.quote(symbol=symbol)
            return self._nse.equity_quote(symbol=symbol)
        except Exception:
            return {"symbol": symbol, "last_price": 0}

    def get_order_book(self, symbol: str) -> dict:
        """Fetch live 5-level order book (market depth) for a symbol.

        Returns the raw NSE quote dict containing the ``orderBook`` field
        with buyPrice1..5 / buyQuantity1..5 and sellPrice1..5 /
        sellQuantity1..5 levels.
        """
        self._check()
        quote = self._nse.quote(symbol=symbol)
        if not quote:
            raise ValueError(f"No order book data for {symbol}")
        return quote

    def get_max_pain(self, symbol: str, expiry_date: date = None) -> float:
        """Get max pain from NseIndiaApi built-in calculation.

        Args:
            symbol: Symbol (e.g. 'NIFTY')
            expiry_date: Expiry date. If None, uses the nearest expiry.
        """
        self._check()
        chain_data = self._nse.option_chain(symbol=symbol)
        records = chain_data.get("records", {})
        expiries = records.get("expiryDates", [])
        if not expiries:
            raise ValueError(f"No expiry dates found for {symbol}")
        # Parse the first expiry date
        exp_str = expiries[0]  # e.g. '29-Dec-2026'
        exp_date = datetime.strptime(exp_str, "%d-%b-%Y").date()
        if expiry_date:
            exp_date = expiry_date
        return self._nse.max_pain(chain_data, exp_date)

    def get_compiled_option_chain(self, symbol: str) -> dict:
        """Get compiled option chain with analytics."""
        self._check()
        return self._nse.compile_option_chain(symbol=symbol)

    def list_indices(self) -> list:
        """List all NSE indices."""
        self._check()
        return self._nse.list_indices()

    def get_all_indices(self) -> list:
        """Get all indices with live data (alias for list_indices)."""
        try:
            return self.list_indices()
        except Exception:
            return []

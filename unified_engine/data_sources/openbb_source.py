"""OpenBB data source — universal data platform.

Uses OpenBB (openbb-org/OpenBB) to access multiple data providers
through a unified API. Currently supports yfinance for broad market data.

Install providers:
    pip install openbb-yfinance
    pip install openbb-alpha-vantage  # etc.

Usage:
    from openbb import obb
    df = obb.yfinance.equity.price.historical("AAPL").to_dataframe()
"""
import logging
from datetime import date, datetime
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class OpenBBSource(DataSource):
    """Data source using OpenBB platform.

    Provides access to multiple data providers through a unified API.
    Default provider: yfinance (free, no API key required).
    """

    def __init__(self, provider: str = "yfinance"):
        try:
            from openbb import obb
            self._obb = obb
            self._provider = provider
            self._available = True
        except ImportError:
            self._available = False
            log.warning("OpenBB not installed. Run: pip install openbb openbb-yfinance")
        except Exception as e:
            self._available = False
            log.warning(f"OpenBB init failed: {e}")

    @property
    def name(self) -> str:
        return f"OpenBB({self._provider})"

    def _check(self):
        if not self._available:
            raise RuntimeError("OpenBB is not available")

    def _get_provider_ns(self):
        """Get the provider namespace (e.g., obb.yfinance)."""
        self._check()
        return getattr(self._obb, self._provider, None)

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        """Fetch historical data via OpenBB.

        For Indian stocks, use .NS suffix (e.g., SBIN.NS, RELIANCE.NS).
        For indices, use ^NSEI (NIFTY), ^BSESN (SENSEX).
        """
        ns = self._get_provider_ns()
        if ns is None:
            raise RuntimeError(f"Provider '{self._provider}' not available")

        # Convert symbol for yfinance
        yf_symbol = self._convert_symbol(symbol)

        try:
            result = ns.equity.price.historical(yf_symbol)
            df = result.to_dataframe()
            if df is None or df.empty:
                raise ValueError(f"No data for {symbol}")
            # Filter by date range
            if len(df) > 0:
                df.index = pd.to_datetime(df.index)
                mask = (df.index >= pd.Timestamp(from_date)) & (df.index <= pd.Timestamp(to_date))
                df = df[mask]
            return HistoricalData(symbol=symbol, timeframe=timeframe, data=df)
        except Exception as e:
            raise ValueError(f"OpenBB fetch failed for {symbol}: {e}")

    def get_quote(self, symbol: str) -> dict:
        """Get current quote via OpenBB."""
        ns = self._get_provider_ns()
        if ns is None:
            return {"symbol": symbol, "last_price": 0}
        yf_symbol = self._convert_symbol(symbol)
        try:
            result = ns.equity.price.quote(yf_symbol)
            df = result.to_dataframe()
            if df is not None and not df.empty:
                row = df.iloc[0]
                return {
                    "symbol": symbol,
                    "last_price": float(row.get("close", row.get("price", 0))),
                    "change": float(row.get("change", 0)),
                    "change_percent": float(row.get("change_percent", 0)),
                }
        except Exception:
            pass
        return {"symbol": symbol, "last_price": 0}

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        """Option chain not directly available via yfinance.
        Use NseIndiaApi or jugaad-data for NSE option chains."""
        raise NotImplementedError(
            "Option chain not available via OpenBB/yfinance. "
            "Use NseIndiaApi or jugaad-data for NSE option chains."
        )

    def _convert_symbol(self, symbol: str) -> str:
        """Convert NSE symbol to yfinance format.

        NIFTY → ^NSEI
        SENSEX → ^BSESN
        SBIN → SBIN.NS
        RELIANCE → RELIANCE.NS
        """
        upper = symbol.upper()
        if upper in ("NIFTY", "NIFTY 50", "NIFTY50"):
            return "^NSEI"
        if upper in ("SENSEX", "BSE SENSEX"):
            return "^BSESN"
        if upper in ("BANKNIFTY", "BANK NIFTY"):
            return "^NSEBANK"
        if upper in ("FINNIFTY", "FIN NIFTY"):
            return "^NSFIN"
        # Indian stock: add .NS suffix
        if "." not in symbol and not symbol.startswith("^"):
            return f"{symbol}.NS"
        return symbol

    @classmethod
    def is_available(cls) -> bool:
        try:
            from openbb import obb
            return hasattr(obb, "yfinance")
        except ImportError:
            return False

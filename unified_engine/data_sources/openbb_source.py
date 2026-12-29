"""OpenBB data source — universal data platform (OpenBB 4.7.2).

Uses OpenBB to access multiple data providers through a unified API.
Supports Indian markets via yfinance (.NS suffix for NSE stocks).

Available OpenBB 4.7.2 endpoints:
- obb.equity.price.historical() — equity historical data
- obb.index.price.historical() — index historical data
- obb.derivatives.options.chains() — options chains
- obb.derivatives.options.snapshots() — options snapshots
- obb.derivatives.futures — futures data

Install: pip install openbb==4.7.2
"""
import logging
from datetime import date, datetime
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class OpenBBSource(DataSource):
    """Data source using OpenBB platform (4.7.2).

    Provides access to multiple data providers through a unified API.
    Supports Indian markets via yfinance provider.
    """

    def __init__(self):
        try:
            from openbb import obb
            self._obb = obb
            self._available = True
        except ImportError:
            self._available = False
            log.warning("OpenBB not installed. Run: pip install openbb==4.7.2")
        except Exception as e:
            self._available = False
            log.warning(f"OpenBB init failed: {e}")

    @property
    def name(self) -> str:
        return "OpenBB"

    def _check(self):
        if not self._available:
            raise RuntimeError("OpenBB is not available")

    def _convert_symbol(self, symbol: str) -> str:
        """Convert NSE symbol to yfinance/OpenBB format.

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

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d",
        period: str = "max",
    ) -> HistoricalData:
        """Fetch historical data via OpenBB or direct yfinance.

        For Indian stocks, use .NS suffix (e.g., SBIN.NS, RELIANCE.NS).
        For indices, use ^NSEI (NIFTY), ^BSESN (SENSEX).

        Args:
            symbol: Stock/index symbol
            from_date: Start date
            to_date: End date
            timeframe: Data timeframe (default: 1d)
            period: Data period (1y, 5y, 10y, max) — default: max
        """
        self._check()
        obb_symbol = self._convert_symbol(symbol)

        # Try OpenBB first, fallback to direct yfinance
        df = None
        try:
            is_index = any(x in symbol.upper() for x in ["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"])
            if is_index:
                result = self._obb.index.price.historical(obb_symbol, period=period)
            else:
                result = self._obb.equity.price.historical(obb_symbol, period=period)
            df = result.to_dataframe()
        except Exception:
            pass

        # Fallback to direct yfinance if OpenBB didn't work or returned limited data
        if df is None or df.empty or len(df) < 300:
            try:
                import yfinance as yf
                yf_df = yf.download(obb_symbol, period=period, progress=False)
                if not yf_df.empty:
                    df = yf_df
            except ImportError:
                pass
            except Exception:
                pass

        if df is None or df.empty:
            raise ValueError(f"No data for {symbol}")

        # Filter by date range
        if len(df) > 0:
            df.index = pd.to_datetime(df.index)
            mask = (df.index >= pd.Timestamp(from_date)) & (df.index <= pd.Timestamp(to_date))
            df = df[mask]

        return HistoricalData(symbol=symbol, timeframe=timeframe, data=df)

    def get_quote(self, symbol: str) -> dict:
        """Get current quote via OpenBB."""
        self._check()
        obb_symbol = self._convert_symbol(symbol)
        try:
            is_index = any(x in symbol.upper() for x in ["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"])
            if is_index:
                result = self._obb.index.price.historical(obb_symbol)
            else:
                result = self._obb.equity.price.historical(obb_symbol)
            df = result.to_dataframe()
            if df is not None and not df.empty:
                row = df.iloc[-1]  # Latest
                return {
                    "symbol": symbol,
                    "last_price": float(row.get("close", row.get("price", 0))),
                    "open": float(row.get("open", 0)),
                    "high": float(row.get("high", 0)),
                    "low": float(row.get("low", 0)),
                    "volume": int(row.get("volume", 0)),
                }
        except Exception:
            pass
        return {"symbol": symbol, "last_price": 0}

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        """Get option chain via OpenBB derivatives.options.chains().

        Note: OpenBB options data may require specific providers.
        For NSE option chains, prefer NseIndiaApi or jugaad-data.
        """
        self._check()
        try:
            obb_symbol = self._convert_symbol(symbol)
            result = self._obb.derivatives.options.chains(obb_symbol)
            df = result.to_dataframe()
            if df is None or df.empty:
                raise ValueError(f"No option chain for {symbol}")

            # Convert to OptionChainData format
            strikes = []
            for _, row in df.iterrows():
                strikes.append({
                    "strike": float(row.get("strike", row.get("strike_price", 0))),
                    "ce": {
                        "last_price": float(row.get("ce_last", row.get("call_last", 0))),
                        "oi": int(row.get("ce_oi", row.get("call_oi", 0))),
                        "volume": int(row.get("ce_volume", row.get("call_volume", 0))),
                        "iv": float(row.get("ce_iv", row.get("call_iv", 0))),
                    },
                    "pe": {
                        "last_price": float(row.get("pe_last", row.get("put_last", 0))),
                        "oi": int(row.get("pe_oi", row.get("put_oi", 0))),
                        "volume": int(row.get("pe_volume", row.get("put_volume", 0))),
                        "iv": float(row.get("pe_iv", row.get("put_iv", 0))),
                    },
                })

            underlying = float(df["underlying"].iloc[0]) if "underlying" in df.columns else 0
            return OptionChainData(
                symbol=symbol,
                expiry_date=expiry_date or "",
                underlying_price=underlying,
                timestamp=datetime.now(),
                strikes=strikes,
                raw=df.to_dict(),
            )
        except Exception as e:
            raise NotImplementedError(
                f"OpenBB option chain not available for {symbol}: {e}. "
                "Use NseIndiaApi or jugaad-data for NSE option chains."
            )

    @classmethod
    def is_available(cls) -> bool:
        try:
            from openbb import obb
            return hasattr(obb, "equity")
        except ImportError:
            return False

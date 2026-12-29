"""NSE 20-Year Stocks Data — genuine historical data (2000-2021).

Reads Nifty 50 stocks historical data from the
debaonline4u/NSE-Data GitHub repository.

Coverage: 2000-2021 (~21 years of genuine NSE stock data)
Each stock has a CSV with ~5,000+ daily rows.

Source: https://github.com/debaonline4u/NSE-Data
"""
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)

# Path to the cloned data
DATA_PATH = Path("/workspace/github__debaonline4u__NSE-Data/Nifty50 Stocks 20 Year Data")


class NSE20YearStocksSource(DataSource):
    """Data source for NSE stocks historical data (2000-2021).

    Reads genuine NSE stock data from debaonline4u/NSE-Data repo.
    Covers Nifty 50 stocks with ~21 years of daily data.
    """

    def __init__(self, data_path: Optional[Path] = None):
        self.data_path = data_path or DATA_PATH
        self._available = self.data_path.exists()
        if not self._available:
            log.warning(f"Data path not found: {self.data_path}")

    @property
    def name(self) -> str:
        return "NSE20YearStocks"

    def _check(self):
        if not self._available:
            raise RuntimeError(f"Data path not found: {self.data_path}")

    def list_available_stocks(self) -> list[str]:
        """List all available stock symbols."""
        self._check()
        return [f.stem for f in self.data_path.glob("*.csv")]

    def load_stock(self, symbol: str) -> pd.DataFrame:
        """Load historical data for a stock.

        Args:
            symbol: Stock symbol (e.g., RELIANCE, SBIN)

        Returns:
            DataFrame with Date, Open, High, Low, Close, Volume, etc.
        """
        self._check()
        filepath = self.data_path / f"{symbol.upper()}.csv"
        if not filepath.exists():
            # Try without .NS suffix
            filepath = self.data_path / f"{symbol.upper().replace('.NS', '')}.csv"
        if not filepath.exists():
            raise FileNotFoundError(f"Stock data not found: {symbol}")

        df = pd.read_csv(filepath)
        df['Date'] = pd.to_datetime(df['Date'])
        df = df.set_index('Date')
        return df

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        """Get historical stock data.

        Args:
            symbol: Stock symbol (e.g., RELIANCE)
            from_date: Start date
            to_date: End date

        Returns:
            HistoricalData with OHLCV data
        """
        df = self.load_stock(symbol)

        # Filter by date range
        mask = (df.index >= pd.Timestamp(from_date)) & (df.index <= pd.Timestamp(to_date))
        df = df[mask]

        # Normalize column names
        col_map = {}
        for col in df.columns:
            col_lower = col.lower()
            if 'close' in col_lower and 'prev' not in col_lower:
                col_map[col] = 'close'
            elif 'open' in col_lower:
                col_map[col] = 'open'
            elif 'high' in col_lower:
                col_map[col] = 'high'
            elif 'low' in col_lower:
                col_map[col] = 'low'
            elif 'volume' in col_lower and 'deliverable' not in col_lower:
                col_map[col] = 'volume'
        df = df.rename(columns=col_map)

        return HistoricalData(symbol=symbol, timeframe=timeframe, data=df)

    def get_quote(self, symbol: str) -> dict:
        """Get latest quote for a stock."""
        try:
            df = self.load_stock(symbol)
            if not df.empty:
                latest = df.iloc[-1]
                return {
                    "symbol": symbol,
                    "last_price": float(latest.get("Close", latest.get("close", 0))),
                    "date": str(df.index[-1].date()),
                }
        except Exception:
            pass
        return {"symbol": symbol, "last_price": 0}

    # -- Not implemented ---

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        raise NotImplementedError("Stocks data source — no option chains.")

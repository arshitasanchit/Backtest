"""Base classes and data models for data sources."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional
import pandas as pd


@dataclass
class OptionChainData:
    """Normalized option chain data from any source."""
    symbol: str
    expiry_date: str
    underlying_price: float
    timestamp: datetime
    # Each strike: {"strike": float, "ce": {...}, "pe": {...}}
    strikes: list[dict] = field(default_factory=list)
    raw: Optional[dict] = None

    def to_dataframe(self) -> pd.DataFrame:
        rows = []
        for s in self.strikes:
            row = {"strike": s.get("strike")}
            for leg in ("ce", "pe"):
                leg_data = s.get(leg, {})
                for k, v in leg_data.items():
                    row[f"{leg}_{k}"] = v
            rows.append(row)
        return pd.DataFrame(rows)


@dataclass
class HistoricalData:
    """Normalized historical OHLCV data."""
    symbol: str
    timeframe: str
    data: pd.DataFrame  # columns: open, high, low, close, volume


class DataSource(ABC):
    """Abstract base class for NSE data sources."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Source identifier."""
        pass

    @abstractmethod
    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        """Fetch current option chain for a symbol."""
        pass

    @abstractmethod
    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        """Fetch historical OHLCV data."""
        pass

    @abstractmethod
    def get_quote(self, symbol: str) -> dict:
        """Fetch live quote for a symbol."""
        pass

    def get_order_book(self, symbol: str) -> dict:
        """Fetch live 5-level order book (market depth) for a symbol.

        Sources that do not expose market depth raise NotImplementedError.
        """
        raise NotImplementedError(f"{self.name} does not provide order book data")

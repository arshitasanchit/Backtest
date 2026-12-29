"""NSE Historical Options data source.

Fetches historical NSE F&O options data from the official NSE API.
Endpoint: /api/historicalOR/foCPV

This provides historical option chain data (expired contracts included)
for backtesting purposes.

Source repo reference: mehulhere/fnopy
"""
import logging
from datetime import date, datetime
from typing import Optional

import pandas as pd
import requests

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class NSEHistoricalOptionsSource(DataSource):
    """Data source for NSE historical F&O options data.

    Fetches historical option chain data from NSE's official API.
    Supports expired contracts for backtesting.
    """

    BASE_URL = "https://www.nseindia.com/api/historicalOR/foCPV"
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36',
        'Accept': 'application/json, text/javascript, */*; q=0.01',
        'Accept-Language': 'en-US,en;q=0.5',
    }

    def __init__(self):
        self._available = True

    @property
    def name(self) -> str:
        return "NSEHistorical"

    def _check(self):
        pass

    def get_historical_option_data(
        self,
        symbol: str = "NIFTY",
        option_type: str = "CE",
        strike_price: int = 24000,
        expiry_date: Optional[str] = None,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
    ) -> pd.DataFrame:
        """Fetch historical option data from NSE.

        Args:
            symbol: Underlying symbol (NIFTY, BANKNIFTY, etc.)
            option_type: "CE" or "PE"
            strike_price: Strike price
            expiry_date: Expiry in DD-MMM-YYYY format (e.g., "26-DEC-2024")
            from_date: Start date in DD-MM-YYYY format
            to_date: End date in DD-MM-YYYY format

        Returns:
            DataFrame with historical option data
        """
        self._check()

        # Default dates: last 30 days
        if from_date is None:
            from_date = (datetime.now() - pd.Timedelta(days=30)).strftime("%d-%m-%Y")
        if to_date is None:
            to_date = datetime.now().strftime("%d-%m-%Y")
        if expiry_date is None:
            # Use current month expiry (approximate)
            expiry_date = datetime.now().strftime("%d-%b-%Y").upper()

        year = expiry_date.split("-")[-1] if "-" in expiry_date else str(datetime.now().year)

        params = {
            'from': from_date,
            'to': to_date,
            'instrumentType': 'OPTIDX' if "NIFTY" in symbol.upper() or "BANK" in symbol.upper() else 'OPTSTK',
            'symbol': symbol.upper(),
            'year': year,
            'expiryDate': expiry_date,
            'optionType': option_type,
            'strikePrice': str(strike_price),
        }

        try:
            resp = requests.get(self.BASE_URL, params=params, headers=self.HEADERS, timeout=20)
            resp.raise_for_status()
            payload = resp.json()
            if not payload or not payload.get('data'):
                return pd.DataFrame()
            return pd.DataFrame(payload['data'])
        except Exception as e:
            log.warning(f"NSE historical fetch failed: {e}")
            return pd.DataFrame()

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        """Get current option chain (live)."""
        # For live data, use NseIndiaApi instead
        raise NotImplementedError(
            "Use NseIndiaApi for live option chains. "
            "This source is for historical data."
        )

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        """Get historical underlying data (not options)."""
        raise NotImplementedError(
            "Use OpenBB/yfinance for historical underlying data."
        )

    def get_quote(self, symbol: str) -> dict:
        """Get quote (not available from this source)."""
        return {"symbol": symbol, "last_price": 0}

    def list_expiries(self, symbol: str = "NIFTY") -> list:
        """Get available expiry dates for a symbol.

        Uses NSE API to list expiry dates.
        """
        url = "https://www.nseindia.com/api/option-chain-expiries"
        params = {'symbol': symbol.upper()}
        try:
            resp = requests.get(url, params=params, headers=self.HEADERS, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                return data.get('data', [])
        except Exception:
            pass
        return []

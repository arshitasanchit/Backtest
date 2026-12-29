"""NSE F&O Data Bank — deep historical data (2008-2026).

Downloads genuine NSE F&O bhavcopy files from the
ynnsrinivas/NSE-FNO-Data-bank GitHub repository.

Coverage: 2008-2026 (~18 years of genuine NSE F&O data)
Each daily file contains ~20,000-38,000 rows with 16 columns.

Source: https://github.com/ynnsrinivas/NSE-FNO-Data-bank
"""
import logging
import zipfile
import io
from datetime import datetime, date
from typing import Optional

import pandas as pd
import requests

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class NSEDataBankSource(DataSource):
    """Data source for deep historical NSE F&O data (2008-2026).

    Downloads bhavcopy files from GitHub raw URLs.
    Each file contains daily F&O data including options chains.
    """

    BASE_URL = "https://raw.githubusercontent.com/ynnsrinivas/NSE-FNO-Data-bank/main/data"
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36',
    }

    def __init__(self):
        self._available = True
        self._cache: dict[str, pd.DataFrame] = {}

    @property
    def name(self) -> str:
        return "NSEDataBank"

    def _check(self):
        pass

    def _build_url(self, year: int, month: int, day: int) -> str:
        """Build GitHub raw URL for a bhavcopy file.

        Format: data/{year}/{month:02d}/fo{day:02d}{MON}{year}bhav.csv.zip
        """
        month_names = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN',
                       'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
        mon = month_names[month - 1]
        filename = f"fo{day:02d}{mon}{year}bhav.csv.zip"
        return f"{self.BASE_URL}/{year}/{month:02d}/{filename}"

    def download_bhavcopy(self, year: int, month: int, day: int) -> Optional[pd.DataFrame]:
        """Download and parse a bhavcopy file.

        Args:
            year: Year (e.g., 2008)
            month: Month (1-12)
            day: Day (1-31)

        Returns:
            DataFrame or None if not found
        """
        cache_key = f"{year}-{month:02d}-{day:02d}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        url = self._build_url(year, month, day)
        try:
            resp = requests.get(url, headers=self.HEADERS, timeout=30)
            if resp.status_code != 200 or len(resp.content) < 1000:
                return None

            zf = zipfile.ZipFile(io.BytesIO(resp.content))
            with zf.open(zf.namelist()[0]) as f:
                df = pd.read_csv(f)
            self._cache[cache_key] = df
            return df
        except Exception as e:
            log.warning(f"Failed to download {url}: {e}")
            return None

    def get_nifty_options(
        self,
        year: int,
        month: int,
        option_type: Optional[str] = None,
    ) -> pd.DataFrame:
        """Get NIFTY options data for a specific month.

        Args:
            year: Year (e.g., 2008)
            month: Month (1-12)
            option_type: Filter by "CE" or "PE"

        Returns:
            Combined DataFrame of NIFTY options for the month
        """
        self._check()
        frames = []

        # Get all days in the month
        import calendar
        num_days = calendar.monthrange(year, month)[1]

        for day in range(1, num_days + 1):
            df = self.download_bhavcopy(year, month, day)
            if df is None or df.empty:
                continue
            if 'SYMBOL' in df.columns:
                mask = df['SYMBOL'] == 'NIFTY'
                if 'INSTRUMENT' in df.columns:
                    mask &= df['INSTRUMENT'].isin(['OPTIDX', 'FUTIDX'])
                if option_type and 'OPTION_TYP' in df.columns:
                    mask &= df['OPTION_TYP'] == option_type
                frames.append(df[mask])

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame()

    def list_available_years(self) -> list[int]:
        """List years with available data."""
        return [2008, 2011, 2020, 2021, 2022, 2023, 2024, 2025, 2026]

    # -- DataSource interface ---

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        raise NotImplementedError(
            "Use get_nifty_options() for historical data. "
            "Use NseIndiaApi for live option chains."
        )

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        raise NotImplementedError(
            "Use OpenBB/yfinance for historical underlying data."
        )

    def get_quote(self, symbol: str) -> dict:
        return {"symbol": symbol, "last_price": 0}

"""NSE F&O bhavcopy data source — 5 years of genuine data.

Reads historical NSE F&O bhavcopy CSV files from the
sajal101agrawal/nse-options-last-5-years repository.

Data covers: 2020-2025 (5 years of genuine NSE F&O data)
Each file contains ~35,000 rows with 16 columns:
INSTRUMENT, SYMBOL, EXPIRY_DT, STRIKE_PR, OPTION_TYP,
OPEN, HIGH, LOW, CLOSE, SETTLE_PR, CONTRACTS, VAL_INLAKH,
OPEN_INT, CHG_IN_OI, TIMESTAMP

Source: https://github.com/sajal101agrawal/nse-options-last-5-years
"""
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)

# Path to the cloned bhavcopy data
BHAVCOPY_PATH = Path("/workspace/github__sajal101agrawal__nse-options-last-5-years/bhavcopy/extracted")


class NSEBhavcopySource(DataSource):
    """Data source for NSE F&O bhavcopy historical data.

    Reads genuine NSE F&O bhavcopy CSV files (2020-2025).
    Each file contains daily F&O data including options chains.
    """

    def __init__(self, data_path: Optional[Path] = None):
        self.data_path = data_path or BHAVCOPY_PATH
        self._available = self.data_path.exists()
        if not self._available:
            log.warning(f"Bhavcopy data path not found: {self.data_path}")

    @property
    def name(self) -> str:
        return "NSEBhavcopy"

    def _check(self):
        if not self._available:
            raise RuntimeError(f"Bhavcopy data not available at {self.data_path}")

    def list_available_dates(self) -> list[str]:
        """List all available bhavcopy dates."""
        self._check()
        dates = []
        for f in self.data_path.glob("fo*bhav.csv"):
            # Extract date from filename: fo03DEC2020bhav.csv
            name = f.stem  # fo03DEC2020bhav
            if name.startswith("fo") and name.endswith("bhav"):
                date_part = name[2:-4]  # 03DEC2020
                dates.append(date_part)
        return sorted(dates)

    def load_bhavcopy(self, date_str: str) -> pd.DataFrame:
        """Load a specific bhavcopy file.

        Args:
            date_str: Date in format DDMMMYYYY (e.g., 03DEC2020)

        Returns:
            DataFrame with F&O data
        """
        self._check()
        filepath = self.data_path / f"fo{date_str}bhav.csv"
        if not filepath.exists():
            raise FileNotFoundError(f"Bhavcopy file not found: {filepath}")
        return pd.read_csv(filepath)

    def get_nifty_options(
        self,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        option_type: Optional[str] = None,
    ) -> pd.DataFrame:
        """Get NIFTY options data from bhavcopy files.

        Args:
            from_date: Start date in DDMMMYYYY format
            to_date: End date in DDMMMYYYY format
            option_type: Filter by "CE" or "PE"

        Returns:
            Combined DataFrame of NIFTY options data
        """
        self._check()
        all_dates = self.list_available_dates()

        if from_date:
            all_dates = [d for d in all_dates if d >= from_date]
        if to_date:
            all_dates = [d for d in all_dates if d <= to_date]

        frames = []
        for date_str in all_dates:
            try:
                df = self.load_bhavcopy(date_str)
                # Filter NIFTY options
                if 'SYMBOL' in df.columns:
                    mask = df['SYMBOL'] == 'NIFTY'
                    if 'INSTRUMENT' in df.columns:
                        mask &= df['INSTRUMENT'].isin(['OPTIDX', 'FUTIDX'])
                    if option_type and 'OPTION_TYP' in df.columns:
                        mask &= df['OPTION_TYP'] == option_type
                    frames.append(df[mask])
            except Exception as e:
                log.warning(f"Failed to load {date_str}: {e}")

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame()

    # -- DataSource interface (not fully implemented) ---

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        raise NotImplementedError(
            "Use get_nifty_options() for historical options data. "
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

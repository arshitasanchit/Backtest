"""Factory for creating data sources with automatic fallback."""
import logging
from typing import Optional

from .base import DataSource
from .nselib_source import NselibSource
from .nsedt_source import NsedtSource
from .nseindia_source import NseIndiaApiSource
from .jugaad_source import JugaadDataSource
from .nse_browser_source import NSEBrowserSource
from .openbb_source import OpenBBSource
from .nse_historical_source import NSEHistoricalOptionsSource
from .nse_bhavcopy_source import NSEBhavcopySource
from .nse_databank_source import NSEDataBankSource
from .nse_20year_stocks_source import NSE20YearStocksSource

log = logging.getLogger(__name__)


class DataSourceFactory:
    """Creates data sources with automatic fallback chain.

    Tries sources in order of preference and returns the first available one.
    """

    # Order of preference: NseIndiaApi > jugaad-data > OpenBB > NSEBhavcopy > NSEDataBank > NSE20YearStocks > NSEHistorical > NSEBrowser > nselib > nsedt
    _SOURCE_CLASSES = [
        NseIndiaApiSource,
        JugaadDataSource,
        OpenBBSource,
        NSEBhavcopySource,
        NSEDataBankSource,
        NSE20YearStocksSource,
        NSEHistoricalOptionsSource,
        NSEBrowserSource,
        NselibSource,
        NsedtSource,
    ]

    @classmethod
    def create(
        cls, preferred: Optional[str] = None
    ) -> DataSource:
        """Create a data source.

        Args:
            preferred: Preferred source name (e.g. 'nselib', 'nsedt', 'NseIndiaApi', 'jugaad-data')
                      If None, auto-detects the first available source.

        Returns:
            A DataSource instance.

        Raises:
            RuntimeError: If no data source is available.
        """
        if preferred:
            for cls_obj in cls._SOURCE_CLASSES:
                instance = cls_obj()
                if instance.name == preferred and instance._available:
                    log.info(f"Using preferred data source: {preferred}")
                    return instance
            log.warning(f"Preferred source '{preferred}' not available, falling back to auto-detect")

        # Auto-detect: return first available source
        for cls_obj in cls._SOURCE_CLASSES:
            instance = cls_obj()
            if instance._available:
                log.info(f"Auto-detected data source: {instance.name}")
                return instance

        raise RuntimeError(
            "No NSE data source available. Please install at least one:\n"
            "  pip install nseindia-api   (recommended)\n"
            "  pip install jugaad-data\n"
            "  pip install nselib\n"
            "  pip install nsedt"
        )

    @classmethod
    def list_available(cls) -> list[str]:
        """List all available data source names."""
        available = []
        for cls_obj in cls._SOURCE_CLASSES:
            instance = cls_obj()
            if instance._available:
                available.append(instance.name)
        return available

"""Multi-source NSE data fetching module.

Integrates multiple NSE data libraries:
- nselib (RuchiTanmay/nselib)
- nsedt (pratik141/nsedt)
- NseIndiaApi (BennyThadikaran/NseIndiaApi)
- jugaad-data (jugaad-py/jugaad-data)
"""
from .base import DataSource, OptionChainData, HistoricalData

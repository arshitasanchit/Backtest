# Unified Options Trading Engine

A consolidated options trading engine for Indian markets (NSE/BSE), integrating
multiple open-source repositories into a single, unified platform.

## Features

### 🌐 Multi-Source Data Fetching
Automatically detects and uses the best available NSE data library:
- **NseIndiaApi** (recommended) — retry logic, cookie handling, compiled option chain
- **jugaad-data** — live quotes, historical data, market status
- **nselib** — comprehensive derivatives data
- **nsedt** — alternative NSE API

### 📈 Advanced Analytics
- Put-Call Ratio (PCR)
- Max Pain calculation
- Support/Resistance from OI concentrations
- Greeks (Delta, Gamma, Theta, Vega, Rho)
- Implied Volatility & IV skew
- Gamma Exposure (GEX) approximation
- OI level analysis

### 🎯 9+ Options Strategies
| Strategy | Description |
|----------|-------------|
| `straddle` | Long straddle (volatility play) |
| `iron_condor` | Iron condor (range-bound) |
| `rsi_momentum` | RSI-based momentum |
| `bull_call_spread` | Bull call spread (directional) |
| `bear_put_spread` | Bear put spread (directional) |
| `covered_call` | Covered call (income) |
| `max_pain` | Trade toward max pain strike |
| `pcr_mean_reversion` | PCR-based mean reversion |
| `oi_breakout` | OI-based breakout |

### 💰 Indian Cost Model
Realistic backtesting with actual Indian trading costs:
- Brokerage (Rs 20 min or 0.03%)
- STT (0.025% equity, 0.625% options)
- NSE transaction charges
- SEBI charges
- Stamp duty
- GST (18%)
- Slippage

### 📝 Trading Modes
- **Backtest** — historical simulation
- **Paper** — paper trading via Kite Connect
- **Live** — live trading via Kite Connect

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```bash
# List available data sources
python main.py sources

# List available strategies
python main.py strategies

# Fetch & analyze option chain
python main.py chain NIFTY
python main.py chain BANKNIFTY --gex

# Get live quote
python main.py quote NIFTY

# Calculate trading costs
python main.py costs --segment INDEX_OPTIONS --price 100 --quantity 25

# Run backtest
python main.py backtest --strategy straddle --symbol NIFTY

# Paper trading
python main.py paper --strategy straddle --symbol NIFTY

# Live trading
python main.py live --strategy straddle --symbol NIFTY
```

## Architecture

```
unified_engine/
├── main.py                  # CLI entry point
├── data_sources/            # Pluggable data fetching
│   ├── base.py              # DataSource ABC + data models
│   ├── nselib_source.py     # nselib adapter
│   ├── nsedt_source.py      # nsedt adapter
│   ├── nseindia_source.py   # NseIndiaApi adapter
│   ├── jugaad_source.py     # jugaad-data adapter
│   └── factory.py           # Auto-detect + fallback
├── analytics.py             # Greeks, OI, max pain, PCR, IV, GEX
├── indian_costs.py          # Indian brokerage/tax cost model
├── strategy_engine_enhanced.py  # 9+ strategies + registry
├── financial_math.py        # Black-Scholes Greeks
├── risk_management.py       # Risk management
├── execution_engine.py      # Kite Connect paper/live trading
└── visualizations.py        # Backtest reports
```

## Integrated Repositories

| Repository | Contribution |
|------------|-------------|
| ShabbirHasan1/Options-Trading-Bot | Base engine (strategies, execution, financial math) |
| BennyThadikaran/NseIndiaApi | Data source + compiled option chain |
| jugaad-py/jugaad-data | Live quotes, historical data |
| RuchiTanmay/nselib | Derivatives data |
| pratik141/nsedt | Alternative NSE API |
| heysanjeevv/market-lab | Indian cost model, backtest engine patterns |
| phadmahadev-ops/monetery-terminal | Indian cost model, backtest engine patterns |
| devag7/Indian-Option-MCP | Analytics concepts (Greeks, OI, max pain, PCR) |
| MrChartist/india-s-best-option-hub | Strategy ideas, GEX analysis |
| arshitasanchit/Backtest | Metrics (P&L, win-rate, drawdown, profit factor) |

## Disclaimer

This software is for **educational and research purposes only**. It is **NOT financial advice**.
Trading in derivatives involves substantial risk. Use at your own risk.

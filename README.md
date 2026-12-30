# Backtest preparation

This repository prepares a standard-library Python harness for rule-based options backtests. It does not contain real market data and does not claim that any strategy is verified.

## Included foundation

- Option-chain and trade CSV loaders
- Quote, snapshot, and trade data models
- Net P&L, win-rate, drawdown, and profit-factor metrics
- CLI validation and metrics commands

## Commands

```bash
python3 -m unittest discover -s tests -v
PYTHONPATH=. python3 -m backtest_prep validate-quotes data/example_quotes.csv
PYTHONPATH=. python3 -m backtest_prep metrics data/example_trades.csv
```

The example files are intentionally not included because real market data must be authorized and supplied separately.

## Status

The `unified_engine` CLI now exposes only the Max Pain Call Writing strategy, generalized across supplied Indian underlying universes with the same monthly-option rules. Older strategy commands have been removed. The root `backtest_prep` package remains a generic CSV/metrics harness. No strict real-data backtest or verified win rate is claimed. Genuine intraday full-chain OI data, official contract metadata, and out-of-sample validation are still required.

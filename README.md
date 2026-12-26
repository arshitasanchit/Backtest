# Backtest preparation

This repository prepares a standard-library Python harness for rule-based options backtests. It does not contain real market data and does not claim that any strategy is verified.

## Included foundation

- Option-chain and trade CSV loaders
- Quote, snapshot, and trade data models
- Net P&L, win-rate, drawdown, and profit-factor metrics
- CLI validation and metrics commands
- Jade Lizard and Max Pain entry-selection/settlement harnesses
- Bhairava visible-invariant check with an explicit incomplete-rule blocker
- Strategy readiness notes in `docs/READINESS.md`

## Commands

```bash
python3 -m unittest discover -s tests -v
PYTHONPATH=. python3 -m backtest_prep validate-quotes data/example_quotes.csv
PYTHONPATH=. python3 -m backtest_prep metrics data/example_trades.csv
```

The example files are intentionally not included because real market data must be authorized and supplied separately.

## Status

Real backtests for Bhairava, Jade Lizard, and Max Pain Call Writing have not started. Raw data and complete causal rules are required first. Synthetic tests validate harness behavior only.

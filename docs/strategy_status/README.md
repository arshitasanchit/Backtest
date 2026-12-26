# Strategy status

These folders organize strategy status documentation only. Python implementations remain in `backtest_prep/strategies/`.

- `verified/`: strategies with complete independent raw-data verification. No strategy is currently in this folder.
- `pass-but-unverified/`: strategies with some passing published checks but unresolved independent reproduction or cost issues.
- `ready-for-paper-trade/`: frozen rules that may be tested with paper money only. These strategies are not independently verified and are not live-ready.
- `skipped/`: strategies blocked by incomplete rules or raw data.

A strategy must not be moved to `verified/` until authorized full-period intraday data, executable quotes, full costs and source-ledger reconciliation are complete. The `market_scan` module only ranks supplied candidates; it does not create a verified strategy or a whole-market best pick.

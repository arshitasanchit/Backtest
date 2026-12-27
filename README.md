# Backtest preparation

This repository prepares a standard-library Python harness for rule-based options backtests. It does not contain real market data and does not claim that any strategy is verified.

## Included foundation

- Option-chain and trade CSV loaders
- Quote, snapshot, and trade data models
- Net P&L, win-rate, drawdown, and profit-factor metrics
- CLI validation and metrics commands
- Jade Lizard and Max Pain entry-selection/settlement harnesses
- Chiraga Parquet adapter, IV-based delta estimation and event-driven research runner
- Published-backtest ledger and cost validator with `verify-published` CLI command
- Official NSE UDiFF contract checks, bounded explicit-date ZIP downloads, and an EOD-proxy verifier with `download-nse-udiff`, `verify-nse-contracts`, and `verify-nse-eod` commands
- Local CC0 point-in-time NSE index/F&O membership loading through `nse-membership`; membership metadata is not option-chain or paper-trading data
- Generic whole-market candidate ranking with capital, loss, drawdown and liquidity filters through `market-scan`
- Offline Max Pain paper-trading bot with simulated cash, margin and ledger through `paper-trade`
- Read-only NSE option-chain JSON to paper-snapshot conversion through `nse-snapshot`
- Config-driven unified facade for paper, research, market-scan, and optional OpenChart download modes through `engine run`; plugin status through `engine plugins`
- Local normalized JSON, read-only user-supplied NSE HTTP JSON, and official NSE UDiFF expiry/lot-size metadata adapters for paper mode
- Loopback-only NSE DB live/history and OpenAlgo read-only option-chain connectors, plus normalized snapshot export with EOD paper rejection
- Bhairava skipped for this run because complete rules and raw data are missing
- Strategy readiness notes in `docs/READINESS.md` and categorized status folders in `docs/strategy_status/`
- Chiraga research results and assumptions in `docs/CHIRAGA_RESEARCH.md`

## Commands

```bash
python3 -m unittest discover -s tests -v
PYTHONPATH=. python3 -m backtest_prep validate-quotes data/example_quotes.csv
PYTHONPATH=. python3 -m backtest_prep metrics data/example_trades.csv
PYTHONPATH=. python3 -m backtest_prep verify-published /path/to/published-strategy.json --published-after-costs 9990
PYTHONPATH=. python3 -m backtest_prep download-nse-udiff 2026-09-15 2026-09-29 --output /path/to/nse-udiff --manifest /path/to/nse-sources.json
PYTHONPATH=. python3 -m backtest_prep nse-membership /path/to/fno_membership_history.csv --as-of 2024-11-29 --output fno-members.json
PYTHONPATH=. python3 -m backtest_prep verify-nse-contracts /path/to/published-strategy.json /path/to/nse-udiff
PYTHONPATH=. python3 -m backtest_prep verify-nse-eod /path/to/max-pain.json /path/to/nse-udiff
PYTHONPATH=. python3 -m backtest_prep market-scan /path/to/candidates.json --min-volume 100 --min-oi 1000 --require-quotes
PYTHONPATH=. python3 -m backtest_prep paper-trade /path/to/snapshots.csv --lot-size 65 --official-expiries 2026-01-29 --output paper-ledger.json
PYTHONPATH=. python3 -m backtest_prep nse-snapshot /path/to/nse-option-chain.json --timestamp "2026-12-24 15:50:00" --spot 25280.4 --output snapshots.csv
PYTHONPATH=. python3 -m backtest_prep research /path/to/chiraga/parquet --output results.json
PYTHONPATH=. python3 -m backtest_prep engine plugins
PYTHONPATH=. python3 -m backtest_prep engine run /path/to/engine-config.json --output result.json
```

The research command requires `pyarrow` in the Python environment. It reads Parquet files from a local directory and writes full trade-level JSON results. The market-scan command ranks supplied candidate JSON; see `docs/MARKET_SCAN.md` for its schema and whole-market limitations. The paper-trade command runs the offline Max Pain paper simulator; see `docs/PAPER_TRADING.md` for rules and safety boundaries. The nse-snapshot command converts an authorized read-only NSE option-chain export; see `docs/NSE_LIVE_SNAPSHOT.md` for its source-test results and data boundaries. The download-nse-udiff command fetches only explicitly supplied dates from official NSE archive hosts, validates each ZIP, and optionally records SHA-256/source metadata; its EOD files cannot verify exact intraday fills. The nse-membership command loads local point-in-time index/F&O membership CSVs with half-open date filtering; see [docs/MEMBERSHIP.md](docs/MEMBERSHIP.md) for source, license, coverage, and boundaries. The unified engine facade and all mode/config examples are in [docs/ENGINE.md](docs/ENGINE.md); external connector configs and safety boundaries are in [docs/EXTERNAL_DATA.md](docs/EXTERNAL_DATA.md); the free/open-source repository review is in [docs/ENGINE_REPOS.md](docs/ENGINE_REPOS.md). External engines are not bundled and no real-order connection is provided.

The example files are intentionally not included because real market data must be authorized and supplied separately.

## Status

Strategy statuses are categorized in `docs/strategy_status/`: no strategy is independently verified; Jade Lizard is pass-but-unverified; Max Pain Call Writing is ready for paper trade only; Bhairava is skipped. A bounded Chiraga research backtest has been run for Jade Lizard and Max Pain Call Writing; see `docs/CHIRAGA_RESEARCH.md`. Published Quantsapp ledger and cost reconciliation is documented in `docs/PUBLISHED_VERIFICATION.md`. Official NSE contract checks and the Max Pain EOD-proxy results are documented in `docs/NSE_EOD_VERIFICATION.md`. These are modelled LTP/IV-based results, public-payload checks and EOD proxies, not exact reproductions of the published claims. Synthetic tests validate harness behavior only.

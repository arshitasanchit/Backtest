# Max Pain paper-trading bot

This is an **offline paper-trading simulator** for the frozen Max Pain Call Writing strategy. It does not use real money, real orders, a broker connection, credentials or a public 24/7 deployment.

## Frozen strategy rules

- NIFTY monthly options only, one whole lot.
- Enter at exactly 15:00 IST on the first session with 3–15 calendar days to monthly expiry. Late entries are not allowed.
- Use the monthly NIFTY future for the ATM band when `forward` is supplied; otherwise the snapshot spot is used.
- Calculate max pain from OI within ATM ±12 listed strikes.
- Sell the first call strike at or above `max pain × 1.05`.
- Optional put writing and stop loss are off.
- Exit on the official monthly expiry at or after 15:15 IST.
- Missing exit quotes are not filled from stale data; the paper position remains open and is excluded from closed-trade metrics.

## Input

Use the existing snapshot CSV loader. Required columns are:

```text
timestamp, underlying, expiry, spot, strike, option_type, bid, ask, last, oi, volume, delta
```

`forward` is optional and should contain the monthly NIFTY future price for the forward-based ATM rule. `bid` and `ask` may be blank when `last` is available. `expiry` values must be official monthly expiries; the bot does not infer them using last-Tuesday logic. An authorized read-only NSE option-chain JSON export can be converted with the `nse-snapshot` command; see `docs/NSE_LIVE_SNAPSHOT.md` for timestamp, spot, forward and verification boundaries.

## Run

```bash
PYTHONPATH=. python3 -m backtest_prep paper-trade snapshots.csv \
  --lot-size 65 \
  --official-expiries 2026-01-29,2026-02-24 \
  --initial-cash 100000 \
  --costs-per-order 20 \
  --margin-per-lot 1000 \
  --output paper-ledger.json
```

The bot processes snapshots automatically and writes:

- paper entry and exit events
- closed-trade ledger with gross P&L, fees and net P&L
- open positions, if any
- simulated cash balance and reserved margin
- closed-trade metrics

`initial_cash` is simulated capital. If `margin_per_lot` is supplied, entries require sufficient simulated available cash for margin plus entry costs. Without it, margin is not modeled. While a position is open, `cash_balance` includes the entry credit and is a cash ledger balance, not mark-to-market equity; closed-trade metrics use completed trades only.

## Safety and verification boundary

This is paper trading only. It is not a live trading bot, not a 24/7 service and not evidence that the strategy is independently verified or ready for real money. Real deployment would require separate authorization, risk controls, authorized data and explicit approval.

# Chiraga research backtest

## Data and scope

Source: [chiragaibooks/Option-chain-Parquet](https://github.com/chiragaibooks/Option-chain-Parquet), `data/` directory.

- 36 Parquet files downloaded and checksum-recorded.
- Total size: 82,954,707 bytes.
- Coverage: 2026-08-17 through 2026-10-07; several files are partial days.
- September sensitivity run: 22 files, 2026-09-01 through 2026-09-30.
- Fields include timestamp, expiry, strike, option type, spot, LTP, volume, OI and IV. Some August files also include delta.

The repository does not include an explicit license. This is research use only; do not redistribute the data or treat public availability as redistribution permission.

## Model assumptions

- Monthly expiry is inferred as the last Tuesday of the entry month, or the next month after that expiry. This is only a research assumption: official NSE data shows holiday-shifted expiries such as 2026-03-30, so production verification must use the official contract calendar instead.
- Entry uses the first available snapshot in the scheduled window: Jade 09:30–10:00 and Max Pain 15:00–15:30 IST. The actual timestamp is retained.
- Chiraga LTP is the fill price because bid/ask quotes are unavailable.
- Missing delta is estimated from IV using Black-Scholes with a 6.5% risk-free rate and zero dividend yield. August delta values, when present, are used directly.
- Fees include brokerage only: ₹20 per order. Statutory charges, taxes and bid/ask slippage are excluded.
- Positions without a complete exit in the downloaded data remain open and are excluded from closed-trade metrics.
- Lot size is assumed to be 65 for this 2026 research sample.

## Full 36-file run

| Strategy | Closed trades | Open positions | Gross P&L | Brokerage-only net P&L | Closed-trade WR |
|---|---:|---:|---:|---:|---:|
| Jade Lizard | 0 | 0 | 0.00 | 0.00 | Not calculable |
| Max Pain Call Writing | 1 | 1 | +542.75 | +502.75 | 100% on 1 trade |

Jade skipped: 25 without a qualifying entry, 2 with the monthly contract unavailable, and 9 with no entry-window snapshot.

Max Pain skipped: 12 already-open attempts, 3 with the monthly contract unavailable, 13 without a qualifying entry, and 6 with no entry-window snapshot.

The closed Max Pain trade entered on 2026-09-14 at 15:00 and exited on 2026-09-29 at 15:16. Gross P&L was ₹542.75; brokerage-only fees were ₹40; net was ₹502.75. The open position entered on 2026-08-17 for the 2026-08-25 expiry and remained unclosed because the file ended at 14:32.

## September sensitivity run

| Strategy | Closed trades | Open positions | Gross P&L | Brokerage-only net P&L |
|---|---:|---:|---:|---:|
| Jade Lizard | 0 | 0 | 0.00 | 0.00 |
| Max Pain Call Writing | 1 | 0 | +542.75 | +502.75 |

## Verification boundary

These are modelled research results, not exact reproductions of the Quantsapp backtests. The data does not cover the full published 2025-10-01 to 2026-09-30 period, has no bid/ask quotes, and uses estimated delta and brokerage-only costs. One winning Max Pain trade and zero Jade entries cannot verify or falsify a 100% win-rate claim.

Reproduce with a Python environment containing `pyarrow`:

```bash
PYTHONPATH=. python3 -m backtest_prep research /path/to/chiraga/parquet --output results.json --lot-size 65 --brokerage-per-order 20
```

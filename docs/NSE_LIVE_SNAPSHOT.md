# NSE live snapshot adapter

This adapter converts a read-only NSE option-chain JSON export into the snapshot CSV format used by the offline Max Pain paper bot. It does not place orders, connect a broker, start a public service or perform a backtest by itself.

## Bounded source test

A guest, tier-1, local-only test was run through the cloned `goodnight000/api-anything` checkout:

- `getOptionExpiries` returned NIFTY expiry and strike lists.
- `getOptionChain` for the sample expiry `29-Dec-2026` returned 191 strike rows.
- The conversion produced 376 executable CE/PE quotes; six zero-price/zero-OI sides were skipped.
- `getIndexStocks` supplied spot `25280.4` and timestamp `2026-12-24 15:50:00` for the sample snapshot.
- The converted CSV passed `validate-quotes`; a paper-bot integration smoke produced zero trades because this 15:50 snapshot is not an exact 15:00 entry.
- Full unit suite: 30 tests run, 29 passed and one expected skip.

These are one-snapshot smoke results, not independent strategy verification or evidence of a live trading edge. NSE terms, robots rules and rate limits still apply. Do not use login sessions, CAPTCHA bypasses, paid feeds or automated polling without authorization.

## Convert an export

The input can be a JSON list of NSE rows or an object containing `rows`/`data`. The adapter accepts the field names emitted by the `api-anything` NSE `getOptionChain` operation.

```bash
PYTHONPATH=. python3 -m backtest_prep nse-snapshot /path/to/nse-option-chain.json \
  --timestamp "2026-12-24 15:50:00" \
  --spot 25280.4 \
  --output snapshots.csv

PYTHONPATH=. python3 -m backtest_prep validate-quotes snapshots.csv
```

`--expiry` is optional when the payload contains exactly one expiry. `--underlying` defaults to `NIFTY`; `--forward` is optional. The output can be passed directly to `paper-trade` after supplying the official monthly expiry and lot size.

## Required boundaries

- The option-chain rows do not provide a snapshot timestamp. Supply the authorized index `asOf` timestamp or another truthful market timestamp; the adapter never invents one. The sample uses the index `asOf` value, which is not proof that the option-chain quotes were perfectly synchronized.
- Spot is derived from positive `callUnderlying`/`putUnderlying` values when `--spot` is omitted. Inconsistent underlying values are rejected.
- The adapter does not supply a monthly NIFTY future. Without `--forward`, Max Pain ATM selection uses spot, as documented in `docs/PAPER_TRADING.md`.
- Official monthly expiry and lot size must come from an authorized contract source. The adapter does not infer monthly expiry using last-Tuesday logic or assume a lot size.
- A side with OI but no executable price is rejected rather than silently removing its OI from max-pain calculation. Zero-price/zero-OI sides are skipped.
- Timestamps must be IST in `YYYY-MM-DD HH:MM[:SS]` form. Expiry input may be ISO, `DD-MM-YYYY` or `DD-Mon-YYYY` and is normalized to ISO.

## Example read-only export command

From an `api-anything` checkout with its dependencies installed:

```bash
API_ANYTHING_LOCAL_ONLY=1 API_ANYTHING_CDP_SESSIONS=guest \
  npm run cli -- call nse getOptionChain \
  symbol=NIFTY expiry=29-Dec-2026 \
  --max-tier 1 --timeout 20s --out nse-option-chain.json
```

Use a fresh guest `API_ANYTHING_HOME` when no stored session should be used. This example is a single bounded read, not a continuous market-data loop.

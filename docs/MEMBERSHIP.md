# Point-in-time NSE membership data

The `nse-membership` command reads a user-supplied CSV from [aditya-jha/nse-historical-membership](https://github.com/aditya-jha/nse-historical-membership) and returns the intervals active on a requested date. It is a local data utility; it does not download data, execute the upstream project, place orders, or create a market-data service.

## Source and license

- Code: MIT, as declared by the upstream repository.
- Data: the upstream `LICENSE-DATA` file dedicates the committed data files to CC0 1.0. The upstream README describes the data as derived from public NSE/NSE Indices publications and filings.
- NSE and NSE Indices names and publications remain their owners' property. This repository is not affiliated with or endorsed by NSE.
- The upstream README claims validation tests and coverage checks. Those claims were inspected, but the upstream test suite was not run for this change. Users should independently validate data before relying on it.

No membership data is committed to this repository. Supply the CSV from an authorized local copy.

## Input schemas

F&O membership CSV:

```text
symbol,valid_from,valid_to,source,source_url,circular_no,notes
```

Index membership CSV:

```text
index_id,index_name,symbol,valid_from,valid_to,weightage,source,source_url,notes
```

Both use ISO `YYYY-MM-DD` dates. `valid_to` may be blank. Intervals are half-open:

```text
valid_from <= as_of < valid_to
```

Therefore a symbol whose `valid_to` equals `as_of` is not a member on that date. Blank `valid_to` means that no exit was announced in the supplied data; it does not prove membership forever. Future announced entries and exits are also present in the source and must be interpreted using the same rule.

## Commands

F&O membership:

```bash
PYTHONPATH=. python3 -m backtest_prep nse-membership \
  /path/to/fno_membership_history.csv \
  --as-of 2024-11-29 \
  --output /path/to/fno-members.json
```

Index membership with an index and optional symbol filter:

```bash
PYTHONPATH=. python3 -m backtest_prep nse-membership \
  /path/to/index_membership_history.csv \
  --as-of 2023-01-01 \
  --index "Nifty 50" \
  --symbol ADANIENT
```

The JSON result contains `as_of`, `count`, unique `symbols`, matching `intervals`, and explicit `paper_eligible: false` and `option_chain_data: false` markers. With `--output`, the command writes the complete result and prints a small summary.

## Boundaries and known limitations

- This is membership metadata, not an option chain, OI series, executable quote feed, expiry calendar, lot-size source, or backtest dataset.
- F&O history in the upstream repository starts in 2014. Symbols that joined F&O before 2014 and never left may be absent; do not interpret absence as proof that a symbol was not trading.
- Index coverage and reliability vary by index and period. Read the upstream `COVERAGE.md` and source URLs before using a historical universe.
- The loader validates schema, dates, and interval ordering. It does not validate the factual correctness of every upstream row.
- This does not perform a whole-market option scan. A real scan still needs authorized contracts, quotes/OI, lot sizes, expiries, liquidity, costs, margin rules, and out-of-sample validation.
- The result is not paper-trading eligible and does not verify or disprove any strategy or win-rate claim.

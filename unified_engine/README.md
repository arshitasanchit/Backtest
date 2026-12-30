# Focused NIFTY Max Pain Call Writing Engine

This engine now exposes one strategy only: `max_pain_call_writing`.
It scans eligible **NIFTY monthly-option snapshots** and backtests genuine entry/exit snapshots. It does not place live orders.

## Strategy rules implemented

- NIFTY monthly options only, one official whole lot per entry.
- Official monthly expiry, contract type, lot size, and listed strikes are mandatory metadata; the engine does not infer them.
- Entry is accepted only at exactly **15:00:00 IST**, **3–15 calendar days** before the official monthly expiry.
- ATM reference is the monthly NIFTY future/forward when available, otherwise the snapshot spot is labelled `spot_fallback`.
- ATM is the nearest listed strike. Candidate max-pain strikes are restricted to **ATM ±12 listed strikes**.
- Pain uses **all-chain CE/PE OI**:

  ```text
  Pain(S) = Σ CE OI × max(S − strike, 0) + Σ PE OI × max(strike − S, 0)
  ```

- Minimum pain wins; ties choose the lower strike.
- Sell the first listed CE strike at or above **Max Pain × 1.05** across the whole chain.
- Put writing and stop-loss are off.
- Exit is on the official monthly expiry day strictly **after 15:15 IST**. A missing quote means no fill and no forced exit.
- Entry defaults to the genuine CE bid; exit defaults to the genuine CE ask.

This is naked short-call selling. Upside loss is open-ended and full option-selling margin is required. The engine does not estimate margin without an official/broker margin value.

## Input data

### Official metadata CSV

Required columns:

```text
expiry,contract_type,lot_size,listed_strikes
```

`contract_type` must be `monthly`. `listed_strikes` is a semicolon-separated list of every officially listed strike for that expiry. Example shape:

```text
2026-04-28,monthly,65,23650;23700;23750;24000;24050
```

The list above is only a schema example, not a complete chain. A real scan must supply the complete official list.

### Entry/exit snapshots

A wide CSV/DataFrame should contain one row per listed strike with:

```text
timestamp,expiry,lot_size,strike,ce_oi,pe_oi,ce_bid,ce_ask,spot,future
```

`future` may be empty when the spot fallback is used. `ce_last`, `pe_bid`, `pe_ask`, and `pe_last` are optional. Long-format files with `option_type`, `oi`, `bid`, `ask`, and `last` are also accepted.

Missing OI, missing listed strikes, duplicate strikes, or a lot-size mismatch rejects the snapshot. Missing rows are never interpreted as zero OI.

## Commands

```bash
cd unified_engine

# Shows only max_pain_call_writing
python main.py strategies

# Rank CSV entry snapshots using official metadata
python main.py scan --input /path/to/entries --metadata /path/to/official_metadata.csv

# Show only the best opportunity per entry date
python main.py scan --input /path/to/entries --metadata /path/to/official_metadata.csv --best-only

# Backtest entries against genuine expiry-day exit snapshots
python main.py backtest --entries /path/to/entries --exits /path/to/exits --metadata /path/to/official_metadata.csv --capital 100000

# Live chain scan; official metadata must be supplied explicitly
python main.py scan --source nseindia --expiry 2026-04-28 --contract-type monthly --lot-size 65
```

Generic utilities remain available as `sources`, `chain`, `quote`, `orderbook`, and `costs`. Old VWAP, Jade Lizard, synthetic-backtest, paper-trading, and live-trading commands are not exposed.

## Ranking and backtest semantics

`best_daily` ranks opportunities by **net entry credit after entry costs**, separately for each entry date. This is a scanner ranking, not a forecast of exit P&L. By default, backtest uses the best opportunity per entry date; `--all-entries` evaluates all valid opportunities.

Backtest reports closed trades, open/unclosed positions, net P&L after the repository cost model, win rate, drawdown, and profit factor. Open positions are not force-closed. No validated real-data win rate is claimed by this code.

## Tests

```bash
cd unified_engine
python -m unittest discover -s tests -v
```

## Risk disclaimer

Educational and research software only; not financial advice. Derivatives trading involves substantial risk. Genuine data, official contract metadata, full margin, and out-of-sample validation are required before any real deployment.

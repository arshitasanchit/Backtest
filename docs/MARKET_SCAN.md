# Whole-market candidate scanner

`market_scan` ranks already evaluated option candidates across instruments. It does not generate trading signals, download market data or claim that a strategy is verified.

## Input

Provide a JSON list or an object with a `candidates` list. Each candidate needs:

| Field | Meaning |
|---|---|
| `underlying`, `expiry`, `strike`, `option_type` | Contract identity; option type is `CE` or `PE` |
| `side` | `buy` or `sell` |
| `premium`, `lot_size` | Entry premium per unit and whole-lot quantity |
| `volume`, `oi` | Liquidity inputs |
| `bid`, `ask` | Optional executable quotes; required when `require_quotes` is enabled |
| `net_pnl` or `gross_pnl` | Historical backtest result; gross P&L is converted using `costs` |
| `costs` | Total round-trip costs, default zero |
| `max_drawdown` | Known historical maximum drawdown |
| `margin_required` | Required for selling candidates |
| `max_loss` | Optional finite loss for a defined-risk structure |

Optional fields include `id`, `trades`, and `win_rate_pct`.

## Ranking

For option buying:

```text
capital_required = premium × lot_size + costs
max_loss = capital_required
```

For selling, capital uses the supplied margin plus costs. A selling candidate without a finite `max_loss` is marked `open_ended` and is excluded by default. It can only be included with `allow_open_ended=True` for explicit research.

Eligible candidates are sorted by:

1. `capital_efficiency_pct = 100 × net_pnl / capital_required`, descending
2. lower maximum drawdown
3. lower capital required
4. candidate ID

Candidates are excluded for missing/invalid inputs, non-positive net P&L, insufficient volume/OI, excessive spread, excessive capital, missing quotes when required, or disallowed open-ended risk.

## Command

```bash
PYTHONPATH=. python3 -m backtest_prep market-scan candidates.json \
  --min-volume 100 \
  --min-oi 1000 \
  --max-spread-pct 10 \
  --max-capital 20000 \
  --require-quotes
```

Add `--allow-open-ended` only for an explicit research run involving selling structures.

## Whole-market boundary

A real whole-market scan requires authorized data for every instrument, instrument-specific lot sizes, expiry calendars, tick sizes, margin rules, liquidity thresholds and costs. The local `nse-membership` utility can help define a point-in-time equity/F&O universe, but it does not generate option candidates or supply chains/quotes; see [MEMBERSHIP.md](MEMBERSHIP.md). Historical ranking can be overfit, especially when thousands of candidates are searched. Out-of-sample validation and paper trading are required before any trading decision.

No real market data is included in this repository, and no whole-market best pick is claimed.

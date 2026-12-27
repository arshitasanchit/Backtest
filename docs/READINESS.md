# Strategy readiness

## Status folders

- [Verified](strategy_status/verified/README.md) — currently empty; no strategy is independently verified.
- [Pass but unverified](strategy_status/pass-but-unverified/jade-lizard.md) — Jade Lizard.
- [Ready for paper trade](strategy_status/ready-for-paper-trade/max-pain-call-writing.md) — Max Pain Call Writing, paper trading only.
- [Skipped](strategy_status/skipped/bhairava.md) — Bhairava.

## Jade Lizard

Status: **HOLD / pass-but-unverified**. Entry-selection, settlement and a bounded Chiraga modelled research run are prepared. Official NSE checks confirm all five published entry dates have a monthly contract within the 14-day window and lot size 65, including the holiday-shifted March expiry. The public ledger metrics reconcile, but the published after-cost figure differs from the current charges payload by ₹75.25; see `docs/PUBLISHED_VERIFICATION.md` and `docs/NSE_EOD_VERIFICATION.md`. Exact published-backtest reproduction remains blocked pending authorized monthly NIFTY option chains with delta, bid/ask and fills. Target and stop execution semantics must be confirmed before claiming reproduction of the published result. See `docs/CHIRAGA_RESEARCH.md`.

Implemented input rules:

- Entry only when monthly expiry is at most 14 calendar days away.
- Sell put with delta closest to 0.20 and call with delta closest to 0.30.
- Buy the narrowest listed call width from 100 to 300 points where `short put mid + short call mid - long call mid >= width`.
- Metadata retains the published target, stop, exit and open-ended-selling-risk warnings.

## Max Pain Call Writing

Status: **READY FOR PAPER TRADE / not independently verified**. Max-pain calculation, entry-window filtering, call selection, settlement, an offline paper-trading simulator and a bounded Chiraga modelled research run are prepared. Official NSE checks confirm all 12 monthly expiries and lot sizes. The public ledger, rule-window checks and legacy after-cost figure reconcile; including statutory taxes gives ₹9,972 instead of the published ₹9,990. The official EOD proxy also produces 12 wins but ₹10,307.25 gross versus the published ₹10,580, so it is not an exact reproduction. See `docs/PUBLISHED_VERIFICATION.md` and `docs/NSE_EOD_VERIFICATION.md`. Exact published-backtest reproduction remains blocked pending authorized intraday OI chains and executable quotes. See `docs/CHIRAGA_RESEARCH.md`.

Implemented input rules:

- Entry at 15:00 with 3 to 15 calendar days remaining.
- Max pain uses OI within ATM +/-12 listed strikes.
- Sell the first call strike at or above `max pain * 1.05`.
- Optional put side uses the nearest listed strike at or below `max pain * 0.95`.
- Default stop is none; published exit is monthly expiry at 15:15.

## Bhairava

Status: SKIPPED for this run because complete rules and raw data are missing. Only the visible invariant is implemented:

```text
abs(top10_price_rate) >= 0.05
and breadth_pct >= 60
and volume_ratio >= 2.5
```

A real backtest remains blocked until the complete post-surge/Omega direction rules, warmup and lookback definitions, entry/exit semantics, raw constituent data, option chains, fills and costs are supplied. Calling the backtest function raises `IncompleteRuleError` rather than inventing missing rules.

## Verification boundary

Synthetic tests check harness mechanics only. They do not verify any published 100% claim. Status folders are indexed at the top of this document. Chiraga modelled research results are documented in `docs/CHIRAGA_RESEARCH.md`; public-payload reconciliation is documented in `docs/PUBLISHED_VERIFICATION.md`; official NSE contract checks and the Max Pain EOD proxy are documented in `docs/NSE_EOD_VERIFICATION.md`. Exact published-backtest reproduction still requires authorized intraday raw data, executable quotes and full costs. Frozen-rule paper trading is the next step for Max Pain only, not live deployment.

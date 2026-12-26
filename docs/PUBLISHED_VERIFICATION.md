# Published backtest verification

This document reconciles public Quantsapp strategy payloads with the repository's published-backtest validator. It does not claim independent raw-market-data reproduction. Official NSE contract checks and the bounded EOD proxy are documented in `NSE_EOD_VERIFICATION.md`.

## Sources

- [Max Pain Call Writing](https://www.quantsapp.com/backtesting/strategies/max-pain-buffered-call-writing-monthly)
- [Jade Lizard](https://www.quantsapp.com/backtesting/strategies/jade-lizard-nifty-credit-exceeds-call-width)
- Public payload version: `20261023121135`; sample window: `2025-10-01` through `2026-09-30`.

## Max Pain Call Writing

### Ledger and rules

- 12 trades, 12 wins, 0 losses; gross P&L ₹10,580; win rate 100%; maximum drawdown ₹0.
- Every ledger row has entry at 15:00, exit at 15:15, `monthly expiry` reason, and 14–15 calendar days between entry and exit.
- The published rules are present: enter at 15:00 with 3–15 calendar days to monthly expiry, calculate max pain from OI within ATM ±12 strikes, sell the first call at or above max pain × 1.05, and exit on monthly expiry.

### Costs

- Orders: 24 × ₹20 = ₹480 brokerage.
- Slippage: ₹110.
- Statutory taxes: ₹18.
- Legacy after-cost calculation: ₹10,580 − ₹480 − ₹110 = **₹9,990**, matching the published after-cost figure.
- Including statutory taxes: **₹9,972**.

### Risk and independent-data boundary

This is a naked short call with open-ended upside risk and full option-selling margin. It is not an HLLP option-buying strategy.

The bounded Chiraga research data only overlaps part of the published period. Quantsapp lists August entry on 2026-08-10 with ₹416 P&L and September entry on 2026-09-15 with ₹536.25 P&L. Chiraga starts on 2026-08-17, so the August entry cannot be reproduced from the downloaded files.

Focused September reproduction:

- Chiraga 2026-09-14 15:00: spot 23,398.10, max pain 23,700, selected 24,900 CE at ₹8.40. On 2026-09-29 15:16 the same call's LTP was ₹0.05, giving ₹542.75 gross P&L for 65 quantity.
- Chiraga 2026-09-15 15:00: spot 23,175.90, max pain 23,500, selected 24,700 CE at ₹8.25. The same exit LTP of ₹0.05 gives ₹533.00 gross P&L.
- Quantsapp's published September ledger entry is 2026-09-15 at ₹536.25 P&L, which equals ₹8.25 × 65 with a zero exit value. The published result therefore depends on entry timing and settlement/fill assumptions; it is not an exact independent reproduction.

Different coverage, entry timestamps and fill assumptions prevent exact reproduction.

## Jade Lizard

### Ledger

- 5 trades, 5 wins, 0 losses; gross P&L ₹21,966.75; win rate 100%; maximum drawdown ₹0.
- All five ledger exits are marked `target`.

### Costs and mismatch

- Orders: 30 × ₹20 = ₹600 brokerage.
- Slippage: ₹1,024.
- Statutory taxes: ₹240.
- Legacy after-cost calculation: ₹21,966.75 − ₹600 − ₹1,024 = **₹20,342.75**.
- The published page states **₹20,418** after ₹20 per order and bid-ask slippage, a **₹75.25 difference** from the current public charges payload.
- Including statutory taxes gives **₹20,102.75**.

The ledger metrics reconcile, but the published after-cost figure needs source clarification before it can be treated as verified.

### Risk and sample boundary

This structure includes an uncovered short put with open-ended downside risk. Only five trades are available, so the 100% sample is too small for statistical confidence.

## Reproduce

```bash
PYTHONPATH=. python3 -m backtest_prep verify-published /path/to/max-pain.json --published-after-costs 9990
PYTHONPATH=. python3 -m backtest_prep verify-published /path/to/jade.json --published-after-costs 20418
```

The validator checks trade counts, wins/losses, gross P&L, win rate, order/tax/slippage totals and the published after-cost figure. It does not replace authorized raw option-chain data or an independent backtest.

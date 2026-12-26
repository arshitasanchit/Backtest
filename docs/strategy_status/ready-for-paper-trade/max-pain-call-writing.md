# Max Pain Call Writing — ready for paper trade

Status: **READY FOR PAPER TRADE; not independently verified**.

Passing evidence:

- Public ledger reports 12 trades, 12 wins and ₹10,580 gross P&L; the legacy after-cost figure reconciles.
- Official NSE checks confirm all 12 monthly expiries and lot sizes.
- The official-data EOD proxy also produces 12 wins, with ₹10,307.25 gross P&L, ₹272.75 below the published figure.

Frozen rules for paper trading:

- Enter at 15:00 IST on the first session with 3–15 calendar days to monthly expiry.
- Use the monthly NIFTY future for the ATM band and OI within ATM ±12 strikes.
- Calculate max pain and sell the first call strike at or above max pain × 1.05.
- Optional put writing and stop loss are off by default.
- Exit at 15:15 IST on the official monthly expiry.

Allowed next step: frozen-rule paper trading using authorized intraday data and full costs. The offline `paper-trade` simulator is documented in `docs/PAPER_TRADING.md`; it uses simulated cash and orders only.

Not allowed: live deployment or a 100% win-rate claim. This is naked short call selling with open-ended upside risk and is not HLLP option buying.

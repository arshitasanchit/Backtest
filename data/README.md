# Data requirements

No real market data is included in this repository.

## Option-chain CSV

Required columns:

```text
timestamp,underlying,expiry,spot,strike,option_type,bid,ask,last,oi,volume,delta
```

- `timestamp`: ISO-like market timestamp, for example `2026-03-16 09:30`
- `underlying`: `NIFTY` or another supported underlying
- `expiry`: contract expiry date
- `spot`: underlying spot at the snapshot
- `option_type`: `CE` or `PE`
- `bid`, `ask`: executable quotes when available; columns may be blank when `last` is supplied
- `last`: last traded price, optional
- `forward`: optional monthly NIFTY future price for forward-based ATM selection
- `oi`: numeric open interest; fractional values are preserved
- `volume`: integer traded volume
- `delta`: required for Jade Lizard delta selection; optional for other inputs
- `iv`: optional implied volatility as supplied by the data source

## Trade-result CSV

Required columns:

```text
strategy,entry_time,exit_time,symbol,quantity,gross_pnl,fees
```

## Authorization

Use only public or explicitly authorized data. Do not bypass paywalls, logins, CAPTCHAs, rate limits, or other access controls. Real backtests require raw input data; derived result files alone are not independent verification.

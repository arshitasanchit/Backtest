# Free official-data verification

## Scope

This document records a bounded free-source check using official NSE F&O UDiFF end-of-day files. It is not an independent reproduction of the published intraday backtests.

Thirty-three official ZIP files covering the published Max Pain and Jade Lizard entry and exit dates were downloaded from NSE's public archive. The files were checksum-recorded outside the repository; no market data is committed here.

Official URL pattern:

```text
https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_YYYYMMDD_F_0000.csv.zip
```

The UDiFF rows provide contract expiry, strike, option type, close/last prices, underlying price, open interest, volume and `NewBrdLotQty`. They do not provide intraday bid/ask quotes or the published strategy's exact fills.

## Official contract checks

All 12 published Max Pain monthly expiries match the official NIFTY futures contract calendar, including the holiday-shifted `2026-03-30` expiry. Official lot sizes are 75 for the three 2025 trades and 65 for the nine 2026 trades.

All five Jade Lizard entry dates also have an official monthly contract within the published 14-day window, with lot size 65. This validates contract dates and lot sizes only; it does not validate the three Jade legs, delta selection, target exits or fills.

| Jade entry | Official monthly expiry | Days to expiry | Lot size | Published gross P&L |
|---|---|---:|---:|---:|
| 2026-03-16 | 2026-03-30 | 14 | 65 | ₹6,132.75 |
| 2026-04-15 | 2026-04-28 | 13 | 65 | ₹4,504.50 |
| 2026-05-12 | 2026-05-26 | 14 | 65 | ₹4,407.00 |
| 2026-07-14 | 2026-07-28 | 14 | 65 | ₹3,432.00 |
| 2026-09-16 | 2026-09-29 | 13 | 65 | ₹3,490.50 |

## Max Pain EOD proxy

The proxy evaluates only the 12 published entry dates. It uses EOD open interest, the monthly NIFTY future close for the ATM band, the first call at or above max pain × 1.05, official lot size, and expiry-day EOD close prices. It does not use the published 15:00 entry or 15:15 exit timestamps and excludes costs and slippage.

| Entry | Expiry | Strike | Lot | Published gross | EOD-proxy gross | Difference |
|---|---|---:|---:|---:|---:|---:|
| 2025-10-13 | 2025-10-28 | 26,400 | 75 | ₹487.50 | ₹480.00 | ₹-7.50 |
| 2025-11-10 | 2025-11-25 | 27,100 | 75 | ₹375.00 | ₹360.00 | ₹-15.00 |
| 2025-12-15 | 2025-12-30 | 27,300 | 75 | ₹341.25 | ₹341.25 | ₹0.00 |
| 2026-01-12 | 2026-01-27 | 27,300 | 65 | ₹419.25 | ₹399.75 | ₹-19.50 |
| 2026-02-09 | 2026-02-24 | 27,100 | 65 | ₹650.00 | ₹672.75 | ₹22.75 |
| 2026-03-16 | 2026-03-30 | 24,700 | 65 | ₹2,964.00 | ₹2,648.75 | ₹-315.25 |
| 2026-04-13 | 2026-04-28 | 25,200 | 65 | ₹1,391.00 | ₹1,280.50 | ₹-110.50 |
| 2026-05-11 | 2026-05-26 | 25,200 | 65 | ₹1,098.50 | ₹1,498.25 | ₹399.75 |
| 2026-06-15 | 2026-06-30 | 25,000 | 65 | ₹1,417.00 | ₹1,335.75 | ₹-81.25 |
| 2026-07-13 | 2026-07-28 | 25,450 | 65 | ₹484.25 | ₹455.00 | ₹-29.25 |
| 2026-08-10 | 2026-08-25 | 25,750 | 65 | ₹416.00 | ₹386.75 | ₹-29.25 |
| 2026-09-15 | 2026-09-29 | 24,700 | 65 | ₹536.25 | ₹448.50 | ₹-87.75 |

Summary:

- EOD-proxy result: 12 trades, 12 wins, 0 losses, gross P&L **₹10,307.25**, maximum drawdown ₹0.
- Published result: 12 trades, 12 wins, gross P&L **₹10,580.00**.
- Total difference: **−₹272.75**; only one trade matches exactly to the paisa.
- The proxy supports the direction of the published sample but does not verify its exact P&L or its 15:00/15:15 execution rules.

## Free intraday sources evaluated but not used for the claim

- TradeMarkk/codepyx23 Hugging Face data has a CC BY-NC 4.0 license, but the downloaded monthly files have sparse coverage and missing near-ATM rows on important entry timestamps. It cannot support an exact monthly backtest.
- Ved-Aghera Dhan rolling data is explicitly shared for research, but its series are ATM-relative rolling series without expiry labels. Official NSE matching identified nearest-weekly contracts, not the monthly contracts required by these strategies. It was not used for monthly verification.
- Public GitHub datasets without clear redistribution rights were not used for independent verification.

## Reproduce

Download only the required dates into a directory outside the repository, optionally recording source URLs and SHA-256 checksums:

```bash
PYTHONPATH=. python3 -m backtest_prep download-nse-udiff \
  2026-09-15 2026-09-29 \
  --output /path/to/nse-udiff \
  --manifest /path/to/nse-sources.json
```

Then run the existing verification commands:

```bash
PYTHONPATH=. python3 -m backtest_prep verify-nse-contracts /path/to/max-pain.json /path/to/nse-udiff
PYTHONPATH=. python3 -m backtest_prep verify-nse-contracts /path/to/jade.json /path/to/nse-udiff
PYTHONPATH=. python3 -m backtest_prep verify-nse-eod /path/to/max-pain.json /path/to/nse-udiff
```

The directory must contain the official `BhavCopy_NSE_FO_0_0_0_YYYYMMDD_F_0000.csv.zip` files for the required dates. The downloader validates the ZIP and UDiFF header but does not turn EOD rows into intraday quotes.

## Decision boundary

The free official-data work is complete to the extent EOD data allows. Exact independent verification still requires authorized intraday option chains with OI, delta/IV methodology, executable quotes, full costs and source ledgers. Jade's ₹75.25 after-cost mismatch also remains unresolved. The next permissible step is frozen-rule paper trading, not a live-trading or 100%-win-rate claim.

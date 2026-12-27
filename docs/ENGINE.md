# Unified engine facade

The `engine` command is a config-driven facade over the existing data loaders, research runner, market scanner, and paper-trading bot. It does not replace those implementations with a second strategy engine and does not place real orders.

## Commands

```bash
PYTHONPATH=. python3 -m backtest_prep engine plugins
PYTHONPATH=. python3 -m backtest_prep engine run /path/to/config.json --output /path/to/result.json
```

`engine plugins` reports data/download plugins and external-engine status. `engine run` reads one JSON object, executes one mode, and prints the result as JSON. With `--output`, the complete result is written to that file and the command prints a small output summary.

## Modes

### Paper trading

Paper mode currently supports only `max_pain_call_writing`. It uses the existing offline `PaperTradingBot`; it is not a continuous live-market loop.

```json
{
  "mode": "paper",
  "strategy": "max_pain_call_writing",
  "data": {
    "type": "csv",
    "paths": ["/path/to/entry-snapshots.csv", "/path/to/exit-snapshots.csv"]
  },
  "lot_size": 65,
  "official_expiries": ["2026-01-29"],
  "initial_cash": 100000,
  "costs_per_order": 20,
  "margin_per_lot": 1000
}
```

Use `data.path` instead of `data.paths` for one CSV file. For a bounded multi-snapshot replay, `data` can also be a list of source configs; the existing paper bot sorts and executes them without creating a continuous live polling loop. `official_expiries` must contain official monthly expiry dates in `YYYY-MM-DD` form and `lot_size` must be the official lot size. The existing frozen rules apply: exact 15:00 IST entry, the eligible 3–15 day window, OI-based max pain, and expiry exit at or after 15:15 IST. Missing exit quotes are not filled from stale data.

Instead of manually supplying those two contract fields, an authorized local NSE UDiFF directory can supply the official metadata:

```json
{
  "mode": "paper",
  "data": {"type": "json", "path": "/path/to/snapshots.json"},
  "contract": {
    "type": "nse_udiff",
    "directory": "/path/to/nse-udiff",
    "entry_date": "2026-01-15"
  },
  "initial_cash": 100000,
  "costs_per_order": 20,
  "margin_per_lot": 1000
}
```

The UDiFF loader selects an official NIFTY futures expiry within the 15-day Max Pain window and requires exactly one positive official lot size. If more than one eligible expiry is present (for example, weekly and monthly rows), it stops and requires an explicit `contract.expiry`; it never guesses or infers a last-Tuesday expiry. It never uses EOD UDiFF prices as 15:00/15:15 fills. Missing or ambiguous contract metadata is an error. The selected metadata is included as `official_contract` in the result for auditability.

This mode is paper trading only: no real money, broker order connection, credentials, live deployment, or 24/7 service is created. Naked short-call risk and margin requirements remain applicable to any real-world interpretation.

### Chiraga research

Research mode dispatches to the existing Chiraga Parquet research runner.

```json
{
  "mode": "research",
  "data": {
    "type": "chiraga",
    "paths": ["/path/to/chiraga/file.parquet"]
  },
  "lot_size": 65,
  "brokerage_per_order": 20
}
```

`data.path` can be used for one Parquet file. This mode requires `pyarrow`. The existing research runner uses its documented last-Tuesday monthly-expiry inference, available LTP fills, and estimated deltas where configured; those are research assumptions, not official-contract verification or an exact reproduction of a published backtest. Use the paper mode and official contract inputs for the frozen paper rules.

### Market scan

Market-scan mode ranks supplied candidate JSON; it does not fetch a whole market by itself.

```json
{
  "mode": "market_scan",
  "data": {
    "type": "json",
    "candidates": [
      {
        "underlying": "NIFTY",
        "expiry": "2026-01-29",
        "strike": 24000,
        "option_type": "CE",
        "side": "buy",
        "premium": 10,
        "lot_size": 65,
        "volume": 100,
        "oi": 1000,
        "bid": 9,
        "ask": 11,
        "gross_pnl": 120,
        "costs": 20,
        "max_drawdown": 5
      }
    ]
  },
  "filters": {
    "min_volume": 100,
    "min_oi": 1000,
    "max_spread_pct": 10,
    "max_capital": 20000,
    "require_quotes": true,
    "allow_open_ended": false
  }
}
```

Instead of inline `candidates`, use `data.path` to read a JSON file containing either a candidate list or an object with a `candidates` list. Open-ended selling is excluded unless `allow_open_ended` is explicitly true. Ranking is historical capital efficiency, not a forecast or a verified whole-market scan.

### OpenChart OHLCV download

OpenChart is an optional OHLCV downloader, not an option-chain, OI, IV, or bid/ask adapter.

```json
{
  "mode": "openchart_download",
  "symbol": "NIFTY 50",
  "segment": "IDX",
  "start": "2026-01-01",
  "end": "2026-01-31",
  "interval": "1d",
  "output": "/path/to/nifty-ohlcv.csv"
}
```

Install the optional dependency separately with `pip install openchart` if you intend to use this mode. The downloader calls OpenChart's read-only `NSEData.historical` interface and writes the returned data, including its timestamp index. OpenChart is not affiliated with or endorsed by NSE India; use it only for authorized research/educational access and follow the source terms. No authentication is required by OpenChart, but that does not grant permission to bypass source controls or rate limits.

### Read-only NSE HTTP snapshot

`nse_http` accepts a user-supplied, authorized read-only NSE option-chain JSON URL and applies the existing strict NSE normalizer. It supports the existing flat rows, `data` lists, and nested NSE v3 `records.data` rows with `CE`/`PE` fields. It performs one bounded GET per engine run; it does not create a polling loop or a public service.

```json
{
  "mode": "paper",
  "data": {
    "type": "nse_http",
    "url": "https://authorized-source.example/option-chain.json",
    "timestamp": "2026-01-15 15:00:00",
    "expiry": "2026-01-29",
    "spot": 23000,
    "forward": 24000
  },
  "lot_size": 65,
  "official_expiries": ["2026-01-29"]
}
```

The timestamp must be truthful and supplied by the caller; the HTTP adapter does not prove that the option-chain quotes and index quote are synchronized. Do not use an endpoint that requires bypassing access controls, and do not put API keys in the URL. The generic `http_json` adapter remains available when the response already uses the normalized snapshot schema below.

### Snapshot export

`export_snapshots` loads any configured snapshot adapter and writes normalized JSON with source/granularity metadata:

```json
{
  "mode": "export_snapshots",
  "data": {"type": "json", "path": "/path/to/input-snapshots.json"},
  "output": "/path/to/normalized-snapshots.json"
}
```

Live external batches can be paper-eligible; EOD history batches are explicitly marked false and are rejected by paper mode. See [EXTERNAL_DATA.md](EXTERNAL_DATA.md) for the NSE DB and OpenAlgo connector configs and security boundaries.

## Data and contract adapters

| Name | Config | What it does | Important boundary |
| --- | --- | --- | --- |
| `csv` | `path` or `paths` | Loads normalized option-chain snapshot CSV files | Local files only; quotes must contain a usable price |
| `json` | `path` or `paths` | Loads one or more normalized snapshot JSON files | Local files only; same normalized schema as HTTP JSON |
| `nse_json` | `path`, `timestamp`, optional `underlying`, `expiry`, `spot`, `forward` | Converts a saved NSE option-chain JSON response to a snapshot | Does not fetch live data or prove timestamp synchronization; caller supplies official contract inputs |
| `nse_http` | `url`, `timestamp`, optional `underlying`, `expiry`, `spot`, `forward` | Performs one read-only GET and converts raw NSE option-chain JSON | User must supply an authorized URL and truthful timestamp; no polling or synchronization claim |
| `nse_db` | `kind: live` or `history`, `symbol`, `trade_date`/`timestamp`, `expiry` | Loopback read-only NSE DB live chain or EOD history export | External service required; EOD batches are not paper-eligible; see [EXTERNAL_DATA.md](EXTERNAL_DATA.md) |
| `openalgo` | `kind: live`, `api_key_env`, `timestamp`, `expiry`, `underlying`, `exchange` | Loopback read-only OpenAlgo option-chain client | Local OpenAlgo/broker service and env key required; no order methods; see [EXTERNAL_DATA.md](EXTERNAL_DATA.md) |
| `chiraga` | `path` or `paths` | Loads Chiraga Parquet snapshots | Requires `pyarrow`; research assumptions still apply |
| `http_json` | `url`, optional `api_key_env`, `api_key_header`, `timeout` | Performs a read-only GET and loads normalized snapshot JSON | Provider-specific response mapping is still required; no trading endpoint is supported |
| `nse_udiff` | `contract.directory`, `contract.entry_date` | Loads official expiry and lot-size metadata for paper mode | Metadata only; EOD prices are not used as intraday fills |

The local `json` and generic HTTP `http_json` adapters expect this normalized shape:

```json
{
  "snapshots": [
    {
      "timestamp": "2026-01-15 15:00:00",
      "underlying": "NIFTY",
      "expiry": "2026-01-29",
      "spot": 23000,
      "forward": 24000,
      "quotes": [
        {
          "strike": 25200,
          "option_type": "CE",
          "bid": 19,
          "ask": 21,
          "last": 20,
          "oi": 0,
          "volume": 10,
          "delta": 0.2,
          "iv": 18.5
        }
      ]
    }
  ]
}
```

A top-level `data` list is accepted as an alternative to `snapshots`. Quote timestamps, underlying, and expiry default to the snapshot values when omitted. `option_type` must be `CE` or `PE`; each quote needs bid/ask or last price. API keys are read only from the environment variable named by `api_key_env` and sent in the configured header. Do not put keys in JSON config, URLs, logs, or commits.

## Plugin status and external engines

```bash
PYTHONPATH=. python3 -m backtest_prep engine plugins
```

The built-in CSV, normalized JSON, NSE JSON/HTTP, NSE DB, OpenAlgo, UDiFF contract, Chiraga, and normalized HTTP JSON adapters are available subject to their local services, dependencies, and input authorization. OpenChart availability is reported separately and requires the optional package.

Backtrader, NautilusTrader, Freqtrade, and TuringTrader are listed as `external_engine` plugins with `available: false` and an explicit “not bundled” detail. They are alternative external systems, not hidden unified runners in this repository. Freqtrade is also crypto-focused rather than an NSE options engine. No integration or compatibility is claimed for them until a real adapter and tests are added. The additional free/open-source repository review, including Bhav and nselib, is recorded in [ENGINE_REPOS.md](ENGINE_REPOS.md).

## Safety and verification

- Paper mode simulates cash and positions only; it never connects a broker order API.
- Use public or authorized read-only data and follow source terms, robots rules, access controls, and rate limits.
- Do not bypass logins, OTP, CAPTCHAs, paywalls, or other access controls.
- Keep API keys in environment variables or secret storage, never in source or chat.
- Official monthly expiries and lot sizes must be supplied for paper trading, either explicitly or from authorized local UDiFF metadata; do not infer them with last-Tuesday logic.
- UDiFF contract loading validates metadata only. It does not turn EOD prices into exact intraday fills or independently verify a strategy.
- No strategy is independently verified merely because this facade runs. Synthetic tests validate wiring and harness behavior only.

Run the complete local checks with:

```bash
python3 -m py_compile backtest_prep/adapters.py backtest_prep/external_adapters.py backtest_prep/engine.py backtest_prep/nse.py backtest_prep/cli.py
PYTHONPATH=. python3 -m unittest discover -s tests -v
git diff --check
```

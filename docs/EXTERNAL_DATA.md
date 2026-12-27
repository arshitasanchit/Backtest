# External read-only data connectors

These connectors add clients for two open-source NSE data platforms to the existing engine. They do not start either service, do not place orders, and do not expose a sandbox service publicly.

## Safety boundaries

- `base_url` must be loopback-only: `127.0.0.1`, `localhost`, or `::1`. Remote URLs, URL-embedded credentials, query strings, and fragments are rejected.
- The NSE DB connector uses only its documented read endpoints. The OpenAlgo connector uses only `POST /api/v1/optionchain`; it has no order, position, cancellation, or analyzer-toggle methods.
- OpenAlgo keys must be named by `api_key_env` and read from the environment. Inline `api_key` config is rejected. Never paste keys into chat, config files, logs, or commits.
- Both connectors require truthful timestamps. A response/server timestamp is not proof that option-chain quotes and the underlying quote are synchronized.
- Official monthly expiry and lot size must still come from the caller or authorized UDiFF metadata. Connector-provided lot sizes are not used to configure the strategy.

## Local point-in-time membership input

The `nse-membership` command reads a local CSV from the CC0-dedicated data files in [aditya-jha/nse-historical-membership](https://github.com/aditya-jha/nse-historical-membership). It performs no network request and executes no upstream code.

```bash
PYTHONPATH=. python3 -m backtest_prep nse-membership \
  /path/to/fno_membership_history.csv \
  --as-of 2024-11-29 \
  --output /path/to/fno-members.json
```

Use `--index "Nifty 50"` for the index-membership CSV and optionally `--symbol` to filter one symbol. Intervals are half-open: `valid_from <= as_of < valid_to`; blank `valid_to` means no exit was announced in the supplied file. See [MEMBERSHIP.md](MEMBERSHIP.md) for the complete schema, license and coverage limitations. Membership rows are not option-chain quotes/OI and are always marked non-paper-eligible.

## Bounded official NSE UDiFF download

The standard-library `download-nse-udiff` command is a bounded data-supply tool for explicitly supplied ISO dates. It does not crawl NSE, discover date ranges, place orders, or create a live service.

```bash
PYTHONPATH=. python3 -m backtest_prep download-nse-udiff \
  2026-09-15 2026-09-29 \
  --output /path/outside/repository/nse-udiff \
  --manifest /path/outside/repository/nse-sources.json \
  --timeout 15 --max-files 31 --max-bytes 20971520
```

Each date maps to the official F&O UDiFF ZIP path on `nsearchives.nseindia.com`, with one attempt to the same path on `archives.nseindia.com` if the first request or ZIP validation fails. The fallback is only a bounded fallback attempt; a live check during this change returned 503 and is not claimed as verified. Requests are sequential, have a timeout, and are limited by file count and compressed bytes. Expanded ZIP content is also capped. Files are written atomically only after ZIP and UDiFF-header validation. The optional manifest records the successful source URL, byte count, and SHA-256 checksum; keep market data and manifests outside the repository unless the repository owner explicitly authorizes otherwise.

These are end-of-day contract/OI/price files. They can supply official monthly expiry and lot-size metadata, but they cannot verify the frozen 15:00 entry or 15:15 exit and must not be used as exact intraday fills. A 404 can mean a holiday or missing file; it is not evidence that a strategy failed.

## NSE Option Chain Database

Source: [sajal101agrawal/nse-option-chain-database](https://github.com/sajal101agrawal/nse-option-chain-database), MIT. The upstream service uses NSE/Samco and optional Kite/Dhan sources; their terms and access controls still apply. Its README also warns that admin routes need protection, so do not expose the service publicly.

### Live option chain

Start and authorize the NSE DB service separately on `127.0.0.1:8001`, then use:

```json
{
  "mode": "paper",
  "data": {
    "type": "nse_db",
    "kind": "live",
    "symbol": "NIFTY",
    "timestamp": "2026-01-15 15:00:00",
    "expiry": "2026-01-29"
  },
  "lot_size": 65,
  "official_expiries": ["2026-01-29"],
  "initial_cash": 100000,
  "costs_per_order": 20,
  "margin_per_lot": 1000
}
```

If `timestamp` is omitted, the adapter uses `nse_option_chain_timestamp` when the provider supplies it; otherwise it stops instead of inventing a time. The response expiry must match the requested expiry. NSE DB decimal IV values are converted to the percentage units expected by this repository.

### Historical EOD export

```json
{
  "mode": "export_snapshots",
  "data": {
    "type": "nse_db",
    "kind": "history",
    "symbol": "NIFTY",
    "trade_date": "2026-01-15",
    "expiry_date": "2026-01-29"
  },
  "output": "/path/to/nse-db-history.json"
}
```

The upstream history endpoint returns daily OHLC/close, OI, volume, IV, and delta fields, not exact 15:00/15:15 intraday quotes. The export labels the snapshot as EOD and uses a `15:30` close label unless the caller supplies an explicit label. **Paper mode rejects this batch** because EOD data cannot verify the frozen exact-time entry/exit rules. The normalized JSON and its `metadata.granularity = "eod"` marker are intended for separate research, not as proof of a Max Pain backtest.

## OpenAlgo

Source: [marketcalls/openalgo](https://github.com/marketcalls/openalgo), AGPL-3.0. A local OpenAlgo instance and an authorized broker/data connection are required separately. Broker market-data entitlement and history availability vary by adapter and account.

Set the API key in the environment, for example with the variable name `OPENALGO_API_KEY`, without placing its value in this repository. Then use:

```json
{
  "mode": "paper",
  "data": {
    "type": "openalgo",
    "kind": "live",
    "api_key_env": "OPENALGO_API_KEY",
    "timestamp": "2026-01-15 15:00:00",
    "expiry": "2026-01-29",
    "underlying": "NIFTY",
    "exchange": "NSE_INDEX"
  },
  "lot_size": 65,
  "official_expiries": ["2026-01-29"],
  "initial_cash": 100000,
  "costs_per_order": 20,
  "margin_per_lot": 1000
}
```

The adapter sends the key only in the OpenAlgo option-chain request body. It requires an explicit quote timestamp because OpenAlgo's `server_ts` is not proof of quote synchronization. Omit `strike_count` when the full chain is needed for Max Pain; a restricted chain can produce an invalid max-pain calculation. `with_greeks` defaults to true.

OpenAlgo's response `forward_price` is deliberately ignored. The strategy uses only an explicitly supplied authorized monthly forward, or spot as its documented fallback. OpenAlgo's generic `/history` OHLCV endpoint is not an option-chain/OI/IV history feed and is not wired as a Max Pain backtest data source.

For a bounded entry/exit replay, paper `data` may be a list of source configs instead of one object. Each item is loaded independently and the snapshots are sorted by the existing paper bot. This is not a continuous polling or 24/7 live-trading loop; every timestamp and source still needs authorization and validation.

## Snapshot export and paper eligibility

`engine run` with `mode: "export_snapshots"` writes normalized snapshot JSON plus source/granularity metadata. Live batches are marked `paper_eligible: true`; EOD history batches are marked false and are rejected by paper mode. Export does not independently verify a strategy or make EOD data suitable for exact-time rules.

The existing `research` mode remains Chiraga-Parquet-only. A genuine Max Pain verification still needs authorized intraday option-chain history with executable quotes, OI, truthful timestamps, official contracts, and out-of-sample validation.

## Tests

`tests/test_external_adapters.py` uses injected fake openers and fixtures only. It covers NSE DB live/history mapping, OpenAlgo live mapping, IV units, environment-key handling, loopback restrictions, EOD export/rejection, and OI-without-price rejection. No real network request or broker connection is made by the tests.

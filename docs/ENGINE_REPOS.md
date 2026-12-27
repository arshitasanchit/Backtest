# Free and open-source repository review

This review looks for repositories that can fill the unified engine's data, contract, backtesting, and paper-trading gaps without credentials or paid infrastructure. A repository license does not automatically grant rights to redistribute its market data or use a provider's API; source terms still apply.

## Selected gap fills

- **Official NSE UDiFF files** are used for official monthly expiry and lot-size metadata through the existing `nse_udiff` contract loader. The new `download-nse-udiff` CLI fetches only explicit dates with bounded requests, ZIP/header validation, and optional SHA-256/source manifests. EOD prices are not reused as exact intraday fills.
- **User-supplied read-only NSE JSON URLs** are supported by `nse_http`, with one bounded GET per run and the existing strict option-chain normalizer. The already-cloned [api-anything](https://github.com/goodnight000/api-anything) NSE mapping informed support for both flat rows and nested `CE`/`PE` v3 responses.
- **Local normalized JSON** is supported by the new `json` adapter, so paper mode is not limited to CSV.
- **[NSE Option Chain Database](https://github.com/sajal101agrawal/nse-option-chain-database)** now has a loopback read-only live/history client. Live chains can feed paper snapshots; EOD history is exported with an explicit non-paper marker.
- **[OpenAlgo](https://github.com/marketcalls/openalgo)** now has a loopback read-only option-chain client using an environment-variable API key. It has no order methods and ignores provider-provided forward/lot-size configuration.
- **[OpenChart](https://github.com/marketcalls/openchart)** remains an optional OHLCV downloader. It is not an option-chain/OI/IV adapter.

## Evaluated repositories

| Repository | License / access | Useful capability | Decision for this engine |
| --- | --- | --- | --- |
| [sajal101agrawal/nse-option-chain-database](https://github.com/sajal101agrawal/nse-option-chain-database) | MIT; self-hosted NSE/Samco history and live NSE/Kite/Dhan sources | NSE option-chain database, live chains, EOD contract history and limited straddle analytics | Added a loopback read-only client; EOD export is not paper-eligible and the external service/admin security remains the operator's responsibility |
| [marketcalls/openalgo](https://github.com/marketcalls/openalgo) | AGPL-3.0; broker plugins and market-data entitlement required | Live option chains, quotes/history, options analytics, analyzer and backtesting tools | Added a loopback read-only option-chain client; no orders, no provider forward/lot-size inference, and no claim of complete historical option-chain coverage |
| [jugaad-py/jugaad-data](https://github.com/jugaad-py/jugaad-data) | Nonstandard YOLO/public-domain license; source uses browser-like NSE requests | NSE historical/live stock and F&O downloads | Not bundled: the official static UDiFF downloader is smaller and avoids the third-party request/session behavior; provider terms still apply |
| [sahilempire/nifty-options-research-lab](https://github.com/sahilempire/nifty-options-research-lab) | MIT; README says market data is not included and lists paid/free external sources | Research strategies, paper broker, historical/intraday loaders | Not bundled as a verified data solution: no market data is included, and its daily/derived-price approaches do not satisfy exact Max Pain timestamps or executable-quote requirements |
| [mementum/backtrader](https://github.com/mementum/backtrader) | GPL-3.0; free open source | Generic OHLCV backtesting, CSV/data feeds, broker simulation | Not bundled: no strategy-compatible option-chain/max-pain adapter or matching margin/fill semantics yet |
| [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader) | LGPL-3.0; free open source | Rust-native deterministic event-driven backtesting | Not bundled: heavy optional runtime and a custom normalized-data/options adapter would be required |
| [fbertram/TuringTrader](https://github.com/fbertram/TuringTrader) | AGPL-3.0; free open source | Desktop backtesting/trading simulator | Not bundled: .NET 6/Visual Studio runtime and no current Python strategy bridge |
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | GPL-3.0; free open source | Crypto backtesting and dry-run infrastructure | Not bundled: crypto-focused, not an NSE options engine |
| [rajmaurya0904/bhav](https://github.com/rajmaurya0904/bhav) | MIT; Upstox access or bundled offline workbook | NSE options backtesting, Indian cost model, deterministic outputs | Not bundled as a direct runner: strategy files are executable Python, offline strike coverage is limited, and margin/SPAN plus data-rights checks remain |
| [RuchiTanmay/nselib](https://github.com/RuchiTanmay/nselib) | Apache-2.0; public NSE reads | Live option-chain and F&O data functions | Not bundled: its browser-like cookie/session retrieval and unofficial endpoints do not fit this session's no-bypass boundary, and it has additional dependencies |
| [pramakrishn/express-option-chain](https://github.com/pramakrishn/express-option-chain) | MIT; requires Kite credentials and Redis | Multi-exchange option-chain streaming | Not bundled: not a no-credential/free-data solution and would require live infrastructure |
| [VarunS2002/Python-NSE-Option-Chain-Analyzer](https://github.com/VarunS2002/Python-NSE-Option-Chain-Analyzer) | GPL-3.0; unofficial GUI/scraper | Interactive option-chain display and CSV export | Not bundled: continuous refresh GUI is not a bounded, deterministic engine adapter |
| [kernc/backtesting.py](https://github.com/kernc/backtesting.py) | AGPL-3.0; free open source | Lightweight generic strategy backtesting | Not bundled: generic OHLCV use does not provide the current option-chain rules without another adapter |

No third-party strategy file or untrusted repository code was executed for this review. The repository README/source metadata was inspected; the nselib source was cloned only to inspect its response shape and access behavior.

## Remaining decision points

- A real Backtrader, NautilusTrader, TuringTrader, or Bhav integration needs a strategy-compatible data feed, official contract handling, fill/margin semantics, license review, and independent tests. Listing a plugin name is not evidence of integration.
- The NSE DB and OpenAlgo additions are client adapters only; no external service was started or live-tested. Continuous live paper trading still needs an authorized read-only market-data source, truthful synchronized timestamps, official expiries/lot sizes, and a bounded local runner. This repository does not provide real orders or a public 24/7 deployment.
- Exact Max Pain verification still needs authorized intraday option-chain history with executable quotes and OI. NSE DB EOD history and OpenAlgo OHLCV history do not satisfy that requirement by themselves.
- A genuine whole-market best-pick scan still needs authorized full-market data and instrument-specific liquidity, cost, margin, expiry, and out-of-sample rules.
- No strategy becomes independently verified or gains a 100% win-rate claim merely because another engine is available.

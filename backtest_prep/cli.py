import argparse
import json
from pathlib import Path

from .data import load_snapshots_csv, load_trades_csv
from .metrics import compute_metrics


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="backtest-prep")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser("validate-quotes")
    validate_parser.add_argument("csv_path")
    metrics_parser = subparsers.add_parser("metrics")
    metrics_parser.add_argument("csv_path")
    verify_parser = subparsers.add_parser("verify-published")
    verify_parser.add_argument("json_path")
    verify_parser.add_argument("--published-after-costs", type=float)
    download_parser = subparsers.add_parser("download-nse-udiff")
    download_parser.add_argument("dates", nargs="+")
    download_parser.add_argument("--output", required=True)
    download_parser.add_argument("--manifest")
    download_parser.add_argument("--timeout", type=float, default=15)
    download_parser.add_argument("--max-files", type=int, default=31)
    download_parser.add_argument("--max-bytes", type=int, default=20 * 1024 * 1024)
    membership_parser = subparsers.add_parser("nse-membership")
    membership_parser.add_argument("csv_path")
    membership_parser.add_argument("--as-of", required=True)
    membership_parser.add_argument("--index")
    membership_parser.add_argument("--symbol")
    membership_parser.add_argument("--output")
    nse_parser = subparsers.add_parser("verify-nse-eod")
    nse_parser.add_argument("json_path")
    nse_parser.add_argument("directory")
    contract_parser = subparsers.add_parser("verify-nse-contracts")
    contract_parser.add_argument("json_path")
    contract_parser.add_argument("directory")
    scan_parser = subparsers.add_parser("market-scan")
    scan_parser.add_argument("json_path")
    scan_parser.add_argument("--min-volume", type=float, default=0)
    scan_parser.add_argument("--min-oi", type=float, default=0)
    scan_parser.add_argument("--max-spread-pct", type=float)
    scan_parser.add_argument("--max-capital", type=float)
    scan_parser.add_argument("--require-quotes", action="store_true")
    scan_parser.add_argument("--allow-open-ended", action="store_true")
    paper_parser = subparsers.add_parser("paper-trade")
    paper_parser.add_argument("csv_path")
    paper_parser.add_argument("--lot-size", type=int, required=True)
    paper_parser.add_argument("--official-expiries", required=True)
    paper_parser.add_argument("--initial-cash", type=float, default=100000)
    paper_parser.add_argument("--costs-per-order", type=float, default=20)
    paper_parser.add_argument("--margin-per-lot", type=float)
    paper_parser.add_argument("--output")
    nse_snapshot_parser = subparsers.add_parser("nse-snapshot")
    nse_snapshot_parser.add_argument("json_path")
    nse_snapshot_parser.add_argument("--timestamp", required=True)
    nse_snapshot_parser.add_argument("--underlying", default="NIFTY")
    nse_snapshot_parser.add_argument("--expiry")
    nse_snapshot_parser.add_argument("--spot", type=float)
    nse_snapshot_parser.add_argument("--forward", type=float)
    nse_snapshot_parser.add_argument("--output", required=True)
    research_parser = subparsers.add_parser("research")
    research_parser.add_argument("directory")
    research_parser.add_argument("--output", required=True)
    research_parser.add_argument("--lot-size", type=int, default=65)
    research_parser.add_argument("--brokerage-per-order", type=float, default=20.0)
    engine_parser = subparsers.add_parser("engine")
    engine_subparsers = engine_parser.add_subparsers(dest="engine_command", required=True)
    engine_run_parser = engine_subparsers.add_parser("run")
    engine_run_parser.add_argument("config")
    engine_run_parser.add_argument("--output")
    engine_subparsers.add_parser("plugins")
    args = parser.parse_args(argv)
    if args.command == "validate-quotes":
        snapshots = load_snapshots_csv(args.csv_path)
        result = {
            "status": "valid",
            "snapshots": len(snapshots),
            "quotes": sum(len(snapshot.quotes) for snapshot in snapshots),
        }
    elif args.command == "metrics":
        result = compute_metrics(load_trades_csv(args.csv_path))
    elif args.command == "verify-published":
        from .published import validate_published_backtest

        detail = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        result = validate_published_backtest(detail, args.published_after_costs)
    elif args.command == "download-nse-udiff":
        from .nse_download import download_nse_udiff

        records = download_nse_udiff(
            args.dates,
            args.output,
            timeout=args.timeout,
            max_files=args.max_files,
            max_bytes=args.max_bytes,
            manifest=args.manifest,
        )
        result = {
            "mode": "nse_udiff_download",
            "files": len(records),
            "bytes": sum(record["bytes"] for record in records),
            "output": args.output,
            "manifest": args.manifest,
            "sources": records,
        }
    elif args.command == "nse-membership":
        from .membership import membership_result

        result = membership_result(
            args.csv_path,
            args.as_of,
            index=args.index,
            symbol=args.symbol,
        )
        if args.output:
            Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
            result = {
                "output": args.output,
                "as_of": result["as_of"],
                "count": result["count"],
            }
    elif args.command == "verify-nse-eod":
        from .nse import run_nse_eod_proxy

        payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        result = run_nse_eod_proxy(payload, args.directory)
    elif args.command == "verify-nse-contracts":
        from .nse import run_nse_contract_checks

        payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        result = run_nse_contract_checks(payload, args.directory)
    elif args.command == "market-scan":
        from .market_scan import ScanFilters, rank_candidates

        payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        candidates = payload["candidates"] if isinstance(payload, dict) else payload
        filters = ScanFilters(
            min_volume=args.min_volume,
            min_oi=args.min_oi,
            max_spread_pct=args.max_spread_pct,
            max_capital=args.max_capital,
            require_quotes=args.require_quotes,
            allow_open_ended=args.allow_open_ended,
        )
        result = rank_candidates(candidates, filters)
    elif args.command == "nse-snapshot":
        from .nse_snapshot import snapshot_from_nse_option_chain, write_snapshot_csv

        payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        snapshot = snapshot_from_nse_option_chain(
            payload,
            timestamp=args.timestamp,
            underlying=args.underlying,
            expiry=args.expiry,
            spot=args.spot,
            forward=args.forward,
        )
        write_snapshot_csv(snapshot, args.output)
        result = {
            "output": args.output,
            "snapshots": 1,
            "quotes": len(snapshot.quotes),
            "underlying": snapshot.underlying,
            "expiry": snapshot.expiry,
            "spot": snapshot.spot,
            "forward": snapshot.forward,
        }
    elif args.command == "paper-trade":
        from .paper_trading import PaperTradingBot

        snapshots = load_snapshots_csv(args.csv_path)
        bot = PaperTradingBot(
            lot_size=args.lot_size,
            official_expiries=args.official_expiries.split(","),
            initial_cash=args.initial_cash,
            costs_per_order=args.costs_per_order,
            margin_per_lot=args.margin_per_lot,
        )
        result = bot.run(snapshots)
        if args.output:
            Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
            result = {
                "output": args.output,
                "mode": result["mode"],
                "closed_trades": len(result["closed_trades"]),
                "open_positions": len(result["open_positions"]),
                "metrics": result["metrics"],
            }
    elif args.command == "engine":
        from .engine import Engine, load_config, plugin_status

        if args.engine_command == "plugins":
            result = {"plugins": plugin_status()}
        else:
            config = load_config(args.config)
            result = Engine().run(config)
            if args.output:
                Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
                result = {"output": args.output, "mode": config.get("mode")}
    elif args.command == "research":
        from .research import run_research_backtests

        paths = sorted(Path(args.directory).glob("*.parquet"))
        result = run_research_backtests(paths, args.lot_size, args.brokerage_per_order)
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
        result = {
            "output": args.output,
            "files": result["data"]["files"],
            "jade_closed_trades": result["jade_lizard"]["closed_trades"],
            "max_pain_closed_trades": result["max_pain"]["closed_trades"],
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

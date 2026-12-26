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
    nse_parser = subparsers.add_parser("verify-nse-eod")
    nse_parser.add_argument("json_path")
    nse_parser.add_argument("directory")
    contract_parser = subparsers.add_parser("verify-nse-contracts")
    contract_parser.add_argument("json_path")
    contract_parser.add_argument("directory")
    research_parser = subparsers.add_parser("research")
    research_parser.add_argument("directory")
    research_parser.add_argument("--output", required=True)
    research_parser.add_argument("--lot-size", type=int, default=65)
    research_parser.add_argument("--brokerage-per-order", type=float, default=20.0)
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
    elif args.command == "verify-nse-eod":
        from .nse import run_nse_eod_proxy

        payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        result = run_nse_eod_proxy(payload, args.directory)
    elif args.command == "verify-nse-contracts":
        from .nse import run_nse_contract_checks

        payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
        result = run_nse_contract_checks(payload, args.directory)
    else:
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

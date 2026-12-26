import argparse
import json

from .data import load_snapshots_csv, load_trades_csv
from .metrics import compute_metrics


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="backtest-prep")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser("validate-quotes")
    validate_parser.add_argument("csv_path")
    metrics_parser = subparsers.add_parser("metrics")
    metrics_parser.add_argument("csv_path")
    args = parser.parse_args(argv)
    if args.command == "validate-quotes":
        snapshots = load_snapshots_csv(args.csv_path)
        result = {
            "status": "valid",
            "snapshots": len(snapshots),
            "quotes": sum(len(snapshot.quotes) for snapshot in snapshots),
        }
    else:
        result = compute_metrics(load_trades_csv(args.csv_path))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

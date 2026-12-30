"""Focused Indian Universe Max Pain Call Writing engine CLI."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from data_sources.factory import DataSourceFactory
from indian_costs import IndianCostModel, ProductType, Segment
from metadata_builder import build_metadata_candidates, write_metadata_candidates
from max_pain_call_writing import (
    OfficialMetadata,
    backtest,
    best_daily_by_symbol,
    best_daily_opportunities,
    calculate_max_pain,
    list_strategies,
    load_chain_csv,
    load_metadata_csv,
    scan_snapshots,
)
from order_book import OrderBook


def setup_logging(level: str = "INFO"):
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def _json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def _print_json(payload):
    print(json.dumps(payload, indent=2, default=_json_default))


def _opportunity_dict(opportunity):
    return asdict(opportunity)


def cmd_sources(_args):
    available = DataSourceFactory.list_available()
    if available:
        print("Available data sources:")
        for source in available:
            print(f"  {source}")
    else:
        print("No data sources available.")


def cmd_strategies(_args):
    print("Available strategies:")
    for name in list_strategies():
        print(f"  {name}")


def _chain_strikes(chain) -> tuple[float, ...]:
    values = []
    for item in chain.strikes:
        value = item.get("strike") if isinstance(item, dict) else item
        values.append(float(value))
    return tuple(values)


def _frame_from_chain(chain, metadata: OfficialMetadata) -> pd.DataFrame:
    frame = chain.to_dataframe()
    frame["symbol"] = metadata.symbol
    frame["segment"] = metadata.segment
    frame["timestamp"] = chain.timestamp
    frame["expiry"] = chain.expiry_date
    frame["lot_size"] = metadata.lot_size
    frame["spot"] = chain.underlying_price
    return frame


def _live_single_metadata_and_frame(args):
    required = (args.symbol, args.expiry, args.contract_type, args.lot_size, args.segment)
    if not all(required):
        raise ValueError("single live scan requires --symbol, --expiry, --contract-type monthly, --lot-size and --segment")
    symbol = args.symbol.strip().upper()
    source = DataSourceFactory.create(args.source)
    chain = source.get_option_chain(symbol, expiry_date=args.expiry)
    mode = getattr(args, "verification_mode", "official")
    metadata = OfficialMetadata(
        expiry=pd.Timestamp(args.expiry).date(),
        lot_size=args.lot_size,
        listed_strikes=_chain_strikes(chain),
        contract_type=args.contract_type,
        symbol=symbol,
        segment=args.segment,
        verification_status="unverified" if mode == "research" else "official",
    )
    return [_frame_from_chain(chain, metadata)], metadata


def _live_universe_frames(args, metadata_map):
    source = DataSourceFactory.create(args.source)
    frames = []
    rejected = []
    selected_symbol = args.symbol.strip().upper() if args.symbol else None
    for (symbol, expiry), metadata in sorted(metadata_map.items(), key=lambda item: (item[0][0], item[0][1])):
        if selected_symbol and symbol != selected_symbol:
            continue
        try:
            chain = source.get_option_chain(symbol, expiry_date=expiry.isoformat())
            frames.append(_frame_from_chain(chain, metadata))
        except Exception as error:
            rejected.append({"symbol": symbol, "expiry": expiry.isoformat(), "reason": str(error)})
    return frames, rejected


def _paper_signal(opportunity) -> dict:
    return {
        "status": "PAPER_SIGNAL",
        "action": "SELL_CE",
        "symbol": opportunity.symbol,
        "segment": opportunity.segment,
        "expiry": opportunity.expiry,
        "strike": opportunity.sell_strike,
        "quantity": opportunity.lot_size,
        "entry_price": opportunity.entry_price,
        "entry_time": opportunity.entry_time,
        "exit_rule": "official monthly expiry after 15:15 IST; missing quote means no fill",
        "real_order_placed": False,
        "verification_status": opportunity.verification_status,
        "research_only": opportunity.research_only,
    }


def cmd_scan(args):
    setup_logging(args.log_level)
    mode = getattr(args, "verification_mode", "official")
    try:
        live_rejected = []
        input_paths = args.input or []
        if isinstance(input_paths, str):
            input_paths = [input_paths]
        if input_paths:
            if not args.metadata:
                raise ValueError("file scan requires --metadata with official symbol, expiry, contract type, lot size, segment and listed strikes")
            frames = []
            for input_path in input_paths:
                frames.extend(load_chain_csv(input_path))
            metadata = load_metadata_csv(args.metadata, verification_mode=mode)
        elif args.metadata:
            metadata = load_metadata_csv(args.metadata, verification_mode=mode)
            frames, live_rejected = _live_universe_frames(args, metadata)
        else:
            frames, metadata = _live_single_metadata_and_frame(args)
        result = scan_snapshots(frames, metadata, verification_mode=mode)
        result.rejected.extend(live_rejected)
        daily = best_daily_opportunities(result.opportunities)
        daily_by_symbol = best_daily_by_symbol(result.opportunities)
        payload = {
            "strategy": "max_pain_call_writing",
            "verification_mode": mode,
            "research_only": mode == "research",
            "scope": "all supplied Indian underlying monthly-option snapshots; no live orders are placed",
            "ranking": "highest net entry credit after entry costs; not an exit-P&L forecast",
            "best_daily": [_opportunity_dict(item) for item in daily],
            "best_daily_by_symbol": [_opportunity_dict(item) for item in daily_by_symbol],
            "opportunities": [] if args.best_only else [_opportunity_dict(item) for item in result.opportunities],
            "rejected": result.rejected,
        }
        if mode == "research":
            payload["note"] = "research_only: unverified provenance is allowed; results are not officially validated"
        if args.paper:
            payload["paper_trades"] = [_paper_signal(item) for item in daily]
        _print_json(payload)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


def cmd_backtest(args):
    mode = getattr(args, "verification_mode", "official")
    try:
        metadata = load_metadata_csv(args.metadata, verification_mode=mode)
        entries = load_chain_csv(args.entries)
        exits = load_chain_csv(args.exits)
        result = backtest(
            entries,
            exits,
            metadata,
            initial_capital=args.capital,
            daily_only=not args.all_entries,
            verification_mode=mode,
        )
        payload = {
            "summary": result.summary(),
            "trades": [asdict(trade) for trade in result.trades],
            "unclosed": [_opportunity_dict(item) for item in result.unclosed],
            "verification_mode": mode,
            "research_only": mode == "research",
            "note": "open positions are not force-closed; margin is not estimated without an official/broker margin value",
        }
        if mode == "research":
            payload["note"] += "; research_only results are not officially validated"
        _print_json(payload)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


def cmd_metadata(args):
    try:
        result = build_metadata_candidates(args.bhavcopy, args.calendar)
        write_metadata_candidates(result, args.output)
        _print_json({
            "output": args.output,
            "candidates": len(result.rows),
            "skipped_weekly": result.skipped_weekly,
            "rejected": result.rejected,
            "verification_status": "candidate",
            "note": "candidate rows are rejected by the strict loader; explicit research mode may use them as unverified",
        })
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


def cmd_chain(args):
    setup_logging(args.log_level)
    try:
        from analytics import analyze_option_chain, calculate_gex_approximation, find_oi_levels

        source = DataSourceFactory.create(args.source)
        chain = source.get_option_chain(args.symbol)
        analytics = analyze_option_chain(chain)
        summary = analytics.summary()
        try:
            pain = calculate_max_pain(
                chain.to_dataframe(),
                chain.underlying_price,
                window=12,
                reference_name="spot_fallback",
            )
            summary["max_pain"] = pain.max_pain_strike
            summary["max_pain_value"] = pain.max_pain_value
        except (ValueError, TypeError):
            pass
        print(f"Underlying: {chain.underlying_price:,.2f}")
        print(f"Expiry: {chain.expiry_date}")
        print(f"Strikes: {len(chain.strikes)}")
        print(f"ATM Strike: {summary['atm_strike']:,.0f}")
        print(f"PCR (OI): {summary['pcr']}")
        print(f"Max Pain (ATM±12 candidates, all-chain OI): {summary['max_pain']:,.0f}")
        print(f"Support: {summary['support']:,.0f}")
        print(f"Resistance: {summary['resistance']:,.0f}")
        levels = find_oi_levels(chain, top_n=3)
        for level in levels["resistance"]:
            print(f"CE OI level: {level['strike']:,.0f} (OI: {level['oi']:,})")
        for level in levels["support"]:
            print(f"PE OI level: {level['strike']:,.0f} (OI: {level['oi']:,})")
        if args.gex:
            gex = calculate_gex_approximation(chain)
            if not gex.empty:
                print(f"Net GEX: {gex['net_gex'].sum():,.0f}")
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


def cmd_quote(args):
    setup_logging(args.log_level)
    try:
        source = DataSourceFactory.create(args.source)
        quote = source.get_quote(args.symbol)
        _print_json(quote)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


def cmd_orderbook(args):
    setup_logging(args.log_level)
    try:
        source = DataSourceFactory.create(args.source)
        quote = source.get_order_book(args.symbol)
        book = OrderBook.from_nse_quote(args.symbol, quote)
        _print_json(book.summary())
    except NotImplementedError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


def cmd_costs(args):
    model = IndianCostModel(product=ProductType[args.product])
    segment = Segment[args.segment]
    quantity = args.quantity * args.lot_size if args.lot_size else args.quantity
    costs = model.round_trip_cost(segment, args.price, args.price, quantity)
    _print_json({"segment": segment.value, "quantity": quantity, "costs": costs.as_dict()})


def _common_parser():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--source", default="auto")
    parser.add_argument("--log-level", default="INFO")
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_parser()
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("sources", help="list data sources").set_defaults(func=cmd_sources)
    subparsers.add_parser("strategies", help="list the focused strategy").set_defaults(func=cmd_strategies)

    chain = subparsers.add_parser("chain", parents=[common], help="fetch and analyze an option chain")
    chain.add_argument("symbol")
    chain.add_argument("--gex", action="store_true")
    chain.set_defaults(func=cmd_chain)

    quote = subparsers.add_parser("quote", parents=[common], help="fetch a quote")
    quote.add_argument("symbol")
    quote.set_defaults(func=cmd_quote)

    orderbook = subparsers.add_parser("orderbook", parents=[common], help="fetch market depth")
    orderbook.add_argument("symbol")
    orderbook.set_defaults(func=cmd_orderbook)

    scan = subparsers.add_parser("scan", parents=[common], help="scan eligible Indian underlying monthly entry snapshots")
    scan.add_argument("--input", action="append", help="CSV file or directory of entry snapshots; repeat for multiple universe folders")
    scan.add_argument("--metadata", help="official metadata CSV; without --input, every row is scanned live")
    scan.add_argument("--symbol", help="optional underlying filter for live universe scan")
    scan.add_argument("--expiry", help="official ISO expiry for single live scan")
    scan.add_argument("--contract-type", choices=["monthly"], help="required for single live scan")
    scan.add_argument("--lot-size", type=int, help="official lot size for single live scan")
    scan.add_argument("--segment", choices=["INDEX_OPTIONS", "STOCK_OPTIONS"], help="required for single live scan")
    scan.add_argument(
        "--verification-mode",
        choices=["official", "research"],
        default="official",
        help="research allows candidate/unverified provenance and labels outputs research_only",
    )
    scan.add_argument("--best-only", action="store_true")
    scan.add_argument("--paper", action="store_true", help="emit paper entry signals only; never places orders")
    scan.set_defaults(func=cmd_scan)

    metadata_parser = subparsers.add_parser("metadata", help="build candidate metadata from NSE bhavcopy and expiry calendars")
    metadata_parser.add_argument("--bhavcopy", required=True, help="official NSE F&O bhavcopy ZIP")
    metadata_parser.add_argument("--calendar", action="append", required=True, help="expiry calendar CSV; repeat for history and upcoming files")
    metadata_parser.add_argument("--output", required=True, help="candidate metadata CSV output path")
    metadata_parser.set_defaults(func=cmd_metadata)

    backtest_parser = subparsers.add_parser("backtest", help="backtest genuine entry and expiry-day exit snapshots")
    backtest_parser.add_argument("--entries", required=True)
    backtest_parser.add_argument("--exits", required=True)
    backtest_parser.add_argument("--metadata", required=True)
    backtest_parser.add_argument("--capital", type=float, default=100000.0)
    backtest_parser.add_argument(
        "--verification-mode",
        choices=["official", "research"],
        default="official",
        help="research allows candidate/unverified provenance and labels outputs research_only",
    )
    backtest_parser.add_argument("--all-entries", action="store_true")
    backtest_parser.set_defaults(func=cmd_backtest)

    costs = subparsers.add_parser("costs", help="calculate Indian trading costs")
    costs.add_argument("--segment", default="INDEX_OPTIONS", choices=[item.name for item in Segment])
    costs.add_argument("--product", default="NRML", choices=[item.name for item in ProductType])
    costs.add_argument("--price", type=float, required=True)
    costs.add_argument("--quantity", type=int, default=1)
    costs.add_argument("--lot-size", type=int)
    costs.set_defaults(func=cmd_costs)
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

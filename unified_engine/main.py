"""Unified Options Trading Engine — main CLI.

Integrates:
- Multi-source NSE data fetching (nselib, nsedt, NseIndiaApi, jugaad-data)
- Advanced options analytics (Greeks, OI, max pain, PCR, IV, GEX)
- 10+ options strategies including Jade Lizard
- VWAP-based intraday strategies (from market-lab)
- Indian cost model for realistic backtesting
- Paper/live trading via Zerodha Kite

Usage:
    python main.py sources                        # List data sources
    python main.py strategies                     # List all strategies
    python main.py vwap-strategies                # List VWAP strategies
    python main.py chain NIFTY                    # Fetch & analyze option chain
    python main.py chain NIFTY --gex              # With GEX analysis
    python main.py quote NIFTY                    # Live quote
    python main.py orderbook RELIANCE             # Live order book + order-flow investigation
    python main.py scan                           # Whole-market scan
    python main.py vwap NIFTY --strategy vwap_pullback  # VWAP backtest signal
    python main.py costs                          # Cost calculator
    python main.py paper --strategy straddle      # Paper trading
    python main.py live --strategy straddle       # Live trading
"""
import argparse
import asyncio
import logging
import sys
import time
from datetime import date, datetime, timedelta

import yaml
import pandas as pd

from data_sources.factory import DataSourceFactory
from analytics import analyze_option_chain, calculate_gex_approximation, find_oi_levels
from indian_costs import IndianCostModel, Segment, ProductType
from strategy_engine_enhanced import list_strategies, get_strategy
from vwap_strategies import (
    compute_features, list_vwap_strategies, get_vwap_strategy,
    VWAP_STRATEGIES,
)
from paper_trading import (
    PaperBroker, PaperTradingRunner, OrderRequest, OrderSide, OrderType,
    MarketHours,
)
from backtest import OptionsBacktestEngine
from order_book import OrderBook


# --- Logging Setup ---
def setup_logging(level: str = "INFO"):
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    )


# --- Commands ---

def cmd_sources(_args):
    """List available data sources."""
    available = DataSourceFactory.list_available()
    if available:
        print("Available data sources:")
        for src in available:
            print(f"  ✓ {src}")
    else:
        print("No data sources available. Install one:")
        print("  pip install nseindia-api   (recommended)")
        print("  pip install jugaad-data")
        print("  pip install nselib")
        print("  pip install nsedt")


def cmd_strategies(_args):
    """List available options strategies."""
    print("Available options strategies:")
    for name in list_strategies():
        print(f"  • {name}")


def cmd_vwap_strategies(_args):
    """List available VWAP intraday strategies."""
    print("Available VWAP intraday strategies (from market-lab):")
    for name in list_vwap_strategies():
        print(f"  • {name}")


def cmd_chain(args):
    """Fetch and analyze option chain for a symbol."""
    setup_logging(args.log_level)
    print(f"\n📊 Fetching option chain for {args.symbol}...")

    try:
        source = DataSourceFactory.create(args.source)
        print(f"   Using data source: {source.name}")

        chain = source.get_option_chain(args.symbol)
        print(f"   Underlying: {chain.underlying_price:,.2f}")
        print(f"   Expiry: {chain.expiry_date}")
        print(f"   Strikes: {len(chain.strikes)}")

        analytics = analyze_option_chain(chain)
        summary = analytics.summary()

        print("\n📈 Analytics:")
        print(f"   ATM Strike:     {summary['atm_strike']:,.0f}")
        print(f"   PCR (OI):       {summary['pcr']}")
        print(f"   Max Pain:       {summary['max_pain']:,.0f}")
        print(f"   Support:        {summary['support']:,.0f}")
        print(f"   Resistance:     {summary['resistance']:,.0f}")
        print(f"   Total CE OI:    {summary['total_ce_oi']:,}")
        print(f"   Total PE OI:    {summary['total_pe_oi']:,}")
        print(f"   IV (ATM):       {summary['iv_atm']}%")
        print(f"   IV Skew:        {summary['iv_skew']}%")

        levels = find_oi_levels(chain, top_n=3)
        print("\n🏗️  Key OI Levels:")
        print("   Resistance (CE OI):")
        for r in levels["resistance"]:
            print(f"      {r['strike']:,.0f}  (OI: {r['oi']:,})")
        print("   Support (PE OI):")
        for s in levels["support"]:
            print(f"      {s['strike']:,.0f}  (OI: {s['oi']:,})")

        if args.gex:
            print("\n⚡ GEX Analysis:")
            gex_df = calculate_gex_approximation(chain)
            if not gex_df.empty:
                total_gex = gex_df["net_gex"].sum()
                print(f"   Net GEX: {total_gex:,.0f}")
                print(f"   {'Positive (supportive)' if total_gex > 0 else 'Negative (amplifying)'}")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)


def cmd_quote(args):
    """Fetch live quote for a symbol."""
    setup_logging(args.log_level)
    print(f"\n💹 Fetching quote for {args.symbol}...")

    try:
        source = DataSourceFactory.create(args.source)
        quote = source.get_quote(args.symbol)
        print(f"   Symbol: {quote.get('symbol', args.symbol)}")
        lp = quote.get('last_price', quote.get('lastPrice', quote.get('last', 'N/A')))
        print(f"   Last Price: {lp}")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)


def cmd_orderbook(args):
    """Fetch live order book (market depth) and investigate order flow."""
    setup_logging(args.log_level)
    print(f"\n📖 Fetching order book for {args.symbol}...")

    try:
        source = DataSourceFactory.create(args.source)
        print(f"   Using data source: {source.name}")

        quote = source.get_order_book(args.symbol)
        book = OrderBook.from_nse_quote(args.symbol, quote)
        s = book.summary()

        print(f"\n   Last Price:     {s['last_price']:,.2f}")
        print(f"   Best Bid/Ask:   {s['best_bid']} / {s['best_ask']}")
        print(f"   Spread:         {s['spread']} ({s['spread_pct']}%)")
        print(f"\n   Order Flow:")
        print(f"      Bid Qty:      {s['bid_quantity']:,}")
        print(f"      Ask Qty:      {s['ask_quantity']:,}")
        print(f"      Imbalance:    {s['imbalance_pct']}% (50 = balanced)")
        print(f"      Signal:       {s['signal']}")
        print(f"      Depth VWAP:   {s['depth_weighted_price']:,.2f}")

        sr = s["support_resistance"]
        print(f"\n   🏗️  Order Book Levels:")
        print("      Support (top bid concentrations):")
        for lvl in sr["support"]:
            print(f"         {lvl['price']:,.2f}  (qty: {lvl['quantity']:,})")
        print("      Resistance (top ask concentrations):")
        for lvl in sr["resistance"]:
            print(f"         {lvl['price']:,.2f}  (qty: {lvl['quantity']:,})")

        if s["large_orders"]:
            print("\n   🐋 Large Orders Detected:")
            for lo in s["large_orders"]:
                print(f"      {lo['side'].upper()} @ {lo['price']:,.2f}  qty={lo['quantity']:,} ({lo['ratio_to_avg']}x avg)")

    except NotImplementedError as e:
        print(f"\n   ⚠️  {e}")
        print("   Tip: order book data is available via the NseIndiaApi source.")
    except Exception as e:
        print(f"\n   ❌ Error: {e}")
        sys.exit(1)


def cmd_scan(args):
    """Whole-market scan — fetch all NSE indices and key symbols."""
    setup_logging(args.log_level)
    print("\n🔍 Whole-market scan...\n")

    try:
        source = DataSourceFactory.create(args.source)
        print(f"   Using data source: {source.name}\n")

        # Try to get all indices (jugaad-data has this)
        if hasattr(source, 'get_all_indices'):
            indices = source.get_all_indices()
            if indices:
                print("📊 NSE Indices:")
                for idx in indices[:10]:  # Top 10
                    name = idx.get('name', idx.get('symbol', 'N/A'))
                    price = idx.get('last', idx.get('lastPrice', idx.get('price', 'N/A')))
                    change = idx.get('change', idx.get('changePercent', 'N/A'))
                    print(f"   {name}: {price} ({change:+}%)" if isinstance(change, (int, float)) else f"   {name}: {price}")
                print()

        # Scan key symbols
        symbols = ["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"]
        print("💹 Key Indices Option Chains:")
        for sym in symbols:
            try:
                chain = source.get_option_chain(sym)
                analytics = analyze_option_chain(chain)
                s = analytics.summary()
                print(f"   {sym}: Price={chain.underlying_price:,.0f}, PCR={s['pcr']}, MaxPain={s['max_pain']:,.0f}")
            except Exception as e:
                print(f"   {sym}: Error — {e}")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)


def cmd_vwap(args):
    """Run VWAP strategy analysis on historical data."""
    setup_logging(args.log_level)
    print(f"\n📈 VWAP Strategy: {args.strategy} on {args.symbol}\n")

    try:
        # Prefer jugaad-data for historical data (NseIndiaApi doesn't provide it)
        from data_sources.jugaad_source import JugaadDataSource
        source = JugaadDataSource()
        if not source._available:
            source = DataSourceFactory.create(args.source)
        print(f"   Using data source: {source.name}")

        # Fetch historical data (last 30 days)
        to_date = date.today()
        from_date = to_date - timedelta(days=30)
        print(f"   Fetching historical data: {from_date} to {to_date}...")

        hist = source.get_historical_data(args.symbol, from_date, to_date, timeframe="1d")
        if hist.data.empty:
            print("   No historical data available.")
            return

        # Compute features including VWAP
        df = hist.data.copy()
        required_cols = {'open', 'high', 'low', 'close', 'volume'}
        if not required_cols.issubset(df.columns):
            # Try common column name variations
            col_map = {}
            for col in df.columns:
                col_lower = col.lower()
                if 'open' in col_lower:
                    col_map[col] = 'open'
                elif 'high' in col_lower:
                    col_map[col] = 'high'
                elif 'low' in col_lower:
                    col_map[col] = 'low'
                elif 'close' in col_lower or col_lower == 'ltp':
                    col_map[col] = 'close'
                elif 'vol' in col_lower:
                    col_map[col] = 'volume'
            df = df.rename(columns=col_map)

        if not {'open', 'high', 'low', 'close'}.issubset(df.columns):
            print(f"   Cannot compute VWAP — missing OHLC columns. Got: {list(df.columns)}")
            return

        if 'volume' not in df.columns:
            df['volume'] = 1  # Indices may not have volume

        f = compute_features(df)
        strategy_fn = get_vwap_strategy(args.strategy)
        signals, stops = strategy_fn(f)

        signal_count = int(signals.sum())
        print(f"   Total bars: {len(f)}")
        print(f"   Signals generated: {signal_count}")

        if signal_count > 0:
            print("\n   Recent signals:")
            signal_indices = f[signals].index[-5:]
            for idx in signal_indices:
                row = f.loc[idx]
                print(f"      {idx}: Close={row['close']:.2f}, VWAP={row['vwap']:.2f}, Stop={stops.loc[idx]:.2f}")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)


def cmd_costs(args):
    """Calculate trading costs for a sample trade."""
    print("\n💰 Indian Trading Cost Calculator\n")

    model = IndianCostModel(product=ProductType[args.product])
    segment = Segment[args.segment]

    quantity = args.quantity
    if args.lot_size:
        quantity = args.quantity * args.lot_size

    costs = model.round_trip_cost(
        segment=segment,
        entry_price=args.price,
        exit_price=args.price,
        quantity=quantity,
    )

    notional = args.price * quantity
    print(f"   Segment:    {segment.value}")
    print(f"   Product:    {args.product}")
    print(f"   Price:      Rs {args.price:,.2f}")
    print(f"   Quantity:   {quantity:,}")
    print(f"   Notional:   Rs {notional:,.2f}")
    print("\n   Cost Breakdown (round-trip):")
    for k, v in costs.as_dict().items():
        if k != "total":
            print(f"      {k.replace('_', ' ').title():<15}: Rs {v:,.2f}")
    print(f"      {'TOTAL':<15}: Rs {costs.total:,.2f}")
    print(f"\n   Cost as % of notional: {costs.total / notional * 100:.4f}%")


async def cmd_paper(args):
    """Paper trading mode via Kite Connect."""
    setup_logging(args.log_level)
    print(f"\n📝 Paper Trading: strategy={args.strategy}, symbol={args.symbol}")
    print("   Loading config.yaml for Kite credentials...")

    try:
        with open('config.yaml', 'r') as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        print("   ❌ config.yaml not found. Create it with Kite API credentials.")
        return

    try:
        from execution_engine import KitePaperTrader
        trader = KitePaperTrader(config, args.strategy, args.symbol, dry_run=True)
        asyncio.run(trader.start())
    except ImportError:
        print("   ⚠️  kiteconnect not installed. Run: pip install kiteconnect")
    except Exception as e:
        print(f"   ❌ Error: {e}")


async def cmd_live(args):
    """Live trading mode via Kite Connect."""
    setup_logging(args.log_level)
    print(f"\n🔴 LIVE Trading: strategy={args.strategy}, symbol={args.symbol}")
    print("   ⚠️  WARNING: This will execute REAL trades with REAL money!")

    confirm = input("   Are you sure? Type 'yes' to continue: ")
    if confirm.lower() != 'yes':
        print("   Aborted.")
        return

    try:
        with open('config.yaml', 'r') as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        print("   ❌ config.yaml not found.")
        return

    try:
        from execution_engine import KiteLiveTrader
        trader = KiteLiveTrader(config, args.strategy, args.symbol, dry_run=True)
        asyncio.run(trader.start())
    except ImportError:
        print("   ⚠️  kiteconnect not installed. Run: pip install kiteconnect")
    except Exception as e:
        print(f"   ❌ Error: {e}")


# --- Paper Trading Commands ---

def cmd_paper_trading(args):
    """Paper trading simulation with real quotes."""
    setup_logging(args.log_level)
    print(f"\n📝 Paper Trading Simulation\n")
    print(f"   Initial Capital: Rs {args.capital:,.2f}")
    print(f"   Symbol: {args.symbol}")
    print(f"   Strike: {args.strike}")
    print(f"   Option Type: {args.option_type}")
    print(f"   Side: {args.side}")
    print(f"   Quantity: {args.quantity}")
    print()

    try:
        source = DataSourceFactory.create(args.source)
        print(f"   Data source: {source.name}")
    except RuntimeError:
        print("   ⚠️  No data source — running in simulation mode")
        source = None

    broker = PaperBroker(initial_capital=args.capital, data_source=source)

    order = OrderRequest(
        symbol=args.symbol,
        strike=args.strike,
        option_type=args.option_type,
        side=OrderSide[args.side],
        quantity=args.quantity,
        order_type=OrderType.MARKET,
    )

    result = broker.place_order(order)
    print(f"\n   Order Status: {result.status.value}")
    print(f"   Fill Price: Rs {result.fill_price:.2f}")
    print(f"   Charges: Rs {result.charges:.2f}")

    summary = broker.get_summary()
    print(f"\n   📊 Portfolio Summary:")
    print(f"      Cash Balance:    Rs {summary['cash_balance']:,.2f}")
    print(f"      Unrealized P&L:  Rs {summary['unrealized_pnl']:,.2f}")
    print(f"      Portfolio Value: Rs {summary['portfolio_value']:,.2f}")
    print(f"      Total Charges:   Rs {summary['total_charges_paid']:.2f}")
    print(f"      Open Positions:  {summary['open_positions']}")

    if summary['positions']:
        print(f"\n   Positions:")
        for p in summary['positions']:
            print(f"      {p['symbol']} {p['strike']} {p['type']}: qty={p['quantity']}, PnL=Rs {p['unrealized_pnl']:.2f}")


def cmd_paper_run(args):
    """Start continuous paper trading runner."""
    setup_logging(args.log_level)
    print(f"\n🔄 Continuous Paper Trading Runner\n")
    print(f"   Market Open: {MarketHours.is_open()}")

    try:
        source = DataSourceFactory.create(args.source)
        print(f"   Data source: {source.name}")
    except RuntimeError:
        print("   ⚠️  No data source — simulation mode")
        source = None

    broker = PaperBroker(initial_capital=args.capital, data_source=source)
    runner = PaperTradingRunner(broker, poll_interval=args.interval)

    print(f"   Starting runner (poll interval: {args.interval}s)...")
    print(f"   Press Ctrl+C to stop.\n")

    try:
        runner.start()
        while True:
            time.sleep(1)
            summary = broker.get_summary()
            print(f"   [{datetime.now().strftime('%H:%M:%S')}] Portfolio: Rs {summary['portfolio_value']:,.2f} | Positions: {summary['open_positions']} | Trades: {summary['total_trades']}")
    except KeyboardInterrupt:
        runner.stop()
        print("\n   Runner stopped.")
        summary = broker.get_summary()
        print(f"   Final Portfolio Value: Rs {summary['portfolio_value']:,.2f}")


# --- Backtest Commands ---

def cmd_backtest_jade(args):
    """Backtest Jade Lizard strategy."""
    setup_logging(args.log_level)
    print(f"\n🧪 Jade Lizard Backtest\n")

    # Generate synthetic option chain data for demonstration
    # In production, this would come from historical data files
    print("   Generating synthetic option chain data...")
    np = __import__('numpy')
    timestamps = [datetime(2024, 12, 1, 9, 15) + timedelta(minutes=i) for i in range(120)]
    atm = args.atm_strike
    interval = args.strike_interval
    strikes = [
        atm - 3 * interval, atm - 2 * interval, atm - interval, atm,
        atm + interval, atm + 2 * interval, atm + 3 * interval, atm + 4 * interval,
    ]
    rows = []
    for ts in timestamps:
        underlying = atm + np.random.randn() * 30
        for strike in strikes:
            rows.append({
                'timestamp': ts,
                'strike': strike,
                'underlying': underlying,
                'ce_ltp': max(1, abs(underlying - strike) * 0.1 + np.random.rand() * 30),
                'pe_ltp': max(1, abs(underlying - strike) * 0.1 + np.random.rand() * 30),
                'ce_oi': np.random.randint(10000, 100000),
                'pe_oi': np.random.randint(10000, 100000),
            })
    oc_df = pd.DataFrame(rows)
    print(f"   Generated: {len(oc_df)} rows, {len(timestamps)} timestamps")

    engine = OptionsBacktestEngine(initial_capital=args.capital, lot_size=args.lot_size)
    result = engine.backtest_jade_lizard(
        oc_df,
        atm_strike=atm,
        strike_interval=interval,
        put_offset=args.put_offset,
        call_offset1=args.call_offset1,
        call_offset2=args.call_offset2,
        hold_bars=args.hold_bars,
    )

    print(f"\n   📊 Backtest Result:")
    summary = result.summary()
    for k, v in summary.items():
        print(f"      {k.replace('_', ' ').title()}: {v}")


def cmd_backtest_maxpain(args):
    """Backtest Max Pain Call Writing strategy."""
    setup_logging(args.log_level)
    print(f"\n🧪 Max Pain Call Writing Backtest\n")

    np = __import__('numpy')
    timestamps = [datetime(2024, 12, 1, 9, 15) + timedelta(minutes=i) for i in range(120)]
    mp = args.max_pain_strike
    interval = args.strike_interval
    strikes = [mp - 2 * interval, mp - interval, mp, mp + interval, mp + 2 * interval, mp + 3 * interval]
    rows = []
    for ts in timestamps:
        underlying = mp + np.random.randn() * 30
        for strike in strikes:
            rows.append({
                'timestamp': ts,
                'strike': strike,
                'underlying': underlying,
                'ce_ltp': max(1, abs(underlying - strike) * 0.1 + np.random.rand() * 30),
                'pe_ltp': max(1, abs(underlying - strike) * 0.1 + np.random.rand() * 30),
                'ce_oi': np.random.randint(10000, 100000),
                'pe_oi': np.random.randint(10000, 100000),
            })
    oc_df = pd.DataFrame(rows)

    engine = OptionsBacktestEngine(initial_capital=args.capital, lot_size=args.lot_size)
    result = engine.backtest_max_pain_call_writing(
        oc_df,
        max_pain_strike=mp,
        strike_interval=interval,
        otm_offset=args.otm_offset,
        hold_bars=args.hold_bars,
    )

    print(f"\n   📊 Backtest Result:")
    summary = result.summary()
    for k, v in summary.items():
        print(f"      {k.replace('_', ' ').title()}: {v}")


# --- CLI Parser ---
def main():
    parser = argparse.ArgumentParser(
        description="Unified Options Trading Engine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--log-level', default='INFO', help="Logging level")
    parser.add_argument('--source', default=None, help="Preferred data source")
    subparsers = parser.add_subparsers(dest='command', help="Commands")

    subparsers.add_parser('sources', help="List available data sources")
    subparsers.add_parser('strategies', help="List options strategies")
    subparsers.add_parser('vwap-strategies', help="List VWAP strategies")

    p_chain = subparsers.add_parser('chain', help="Fetch & analyze option chain")
    p_chain.add_argument('symbol', help="Symbol (e.g. NIFTY, BANKNIFTY)")
    p_chain.add_argument('--gex', action='store_true', help="Include GEX analysis")

    p_quote = subparsers.add_parser('quote', help="Fetch live quote")
    p_quote.add_argument('symbol', help="Symbol")

    p_ob = subparsers.add_parser('orderbook', help="Fetch & investigate live order book (market depth)")
    p_ob.add_argument('symbol', help="Symbol (e.g. RELIANCE, SBIN, TATAMOTORS)")

    subparsers.add_parser('scan', help="Whole-market scan")

    p_vwap = subparsers.add_parser('vwap', help="VWAP strategy analysis")
    p_vwap.add_argument('symbol', help="Symbol")
    p_vwap.add_argument('--strategy', required=True,
                        choices=list(VWAP_STRATEGIES.keys()))

    p_costs = subparsers.add_parser('costs', help="Calculate trading costs")
    p_costs.add_argument('--segment', default='INDEX_OPTIONS',
                         choices=[s.name for s in Segment])
    p_costs.add_argument('--product', default='MIS',
                         choices=[p.name for p in ProductType])
    p_costs.add_argument('--price', type=float, default=100.0)
    p_costs.add_argument('--quantity', type=int, default=25)
    p_costs.add_argument('--lot-size', type=int, default=0)

    p_paper = subparsers.add_parser('paper', help="Paper trading")
    p_paper.add_argument('--strategy', required=True)
    p_paper.add_argument('--symbol', default='NIFTY')

    p_live = subparsers.add_parser('live', help="Live trading")
    p_live.add_argument('--strategy', required=True)
    p_live.add_argument('--symbol', default='NIFTY')

    # Paper trading simulation
    p_pt = subparsers.add_parser('paper-trade', help="Paper trading simulation (single order)")
    p_pt.add_argument('--symbol', default='NIFTY')
    p_pt.add_argument('--strike', type=float, default=24000)
    p_pt.add_argument('--option-type', default='CE', choices=['CE', 'PE'])
    p_pt.add_argument('--side', default='BUY', choices=['BUY', 'SELL'])
    p_pt.add_argument('--quantity', type=int, default=25)
    p_pt.add_argument('--capital', type=float, default=100000)

    # Continuous paper trading runner
    p_pr = subparsers.add_parser('paper-run', help="Continuous paper trading runner")
    p_pr.add_argument('--capital', type=float, default=100000)
    p_pr.add_argument('--interval', type=int, default=5, help="Poll interval in seconds")

    # Backtest: Jade Lizard
    p_bj = subparsers.add_parser('backtest-jade', help="Backtest Jade Lizard strategy")
    p_bj.add_argument('--atm-strike', type=float, default=24000)
    p_bj.add_argument('--strike-interval', type=float, default=100)
    p_bj.add_argument('--put-offset', type=int, default=3)
    p_bj.add_argument('--call-offset1', type=int, default=2)
    p_bj.add_argument('--call-offset2', type=int, default=4)
    p_bj.add_argument('--hold-bars', type=int, default=60)
    p_bj.add_argument('--capital', type=float, default=100000)
    p_bj.add_argument('--lot-size', type=int, default=25)

    # Backtest: Max Pain Call Writing
    p_bm = subparsers.add_parser('backtest-maxpain', help="Backtest Max Pain Call Writing")
    p_bm.add_argument('--max-pain-strike', type=float, default=24000)
    p_bm.add_argument('--strike-interval', type=float, default=100)
    p_bm.add_argument('--otm-offset', type=int, default=2)
    p_bm.add_argument('--hold-bars', type=int, default=60)
    p_bm.add_argument('--capital', type=float, default=100000)
    p_bm.add_argument('--lot-size', type=int, default=25)

    args = parser.parse_args()

    if args.command == 'sources':
        cmd_sources(args)
    elif args.command == 'strategies':
        cmd_strategies(args)
    elif args.command == 'vwap-strategies':
        cmd_vwap_strategies(args)
    elif args.command == 'chain':
        cmd_chain(args)
    elif args.command == 'quote':
        cmd_quote(args)
    elif args.command == 'orderbook':
        cmd_orderbook(args)
    elif args.command == 'scan':
        cmd_scan(args)
    elif args.command == 'vwap':
        cmd_vwap(args)
    elif args.command == 'costs':
        cmd_costs(args)
    elif args.command == 'paper':
        asyncio.run(cmd_paper(args))
    elif args.command == 'live':
        asyncio.run(cmd_live(args))
    elif args.command == 'paper-trade':
        cmd_paper_trading(args)
    elif args.command == 'paper-run':
        cmd_paper_run(args)
    elif args.command == 'backtest-jade':
        cmd_backtest_jade(args)
    elif args.command == 'backtest-maxpain':
        cmd_backtest_maxpain(args)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()

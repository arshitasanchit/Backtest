"""Lane's RSI(2) daily dip strategy — validated real-edge module.

Validated on 10 years of NSE daily data with real Indian costs:
positive expectancy after costs across 3-year blocks including the
most recent period, on RELIANCE, INFY and LT.

Rules (no lookahead — signals at close, executed at next open):
- Entry: RSI(2) <= rsi_entry AND close < SMA(200)
- Exit: RSI(2) >= rsi_exit (next open) OR -stop_pct stop OR max_hold days
- Sizing: risk_pct of capital per trade (stop-based), max 50% capital
  per position
- Costs: IndianCostModel (EQUITY, NRML)

Risk barriers (rukawatay) — ON by default (5% daily loss / 20% drawdown);
pass None to disable:
- max_daily_loss_pct: block new entries for the rest of a day once that
  day's realized loss exceeds this fraction of capital
- max_drawdown_pct: permanently halt new entries once realized drawdown
  from peak equity exceeds this fraction of capital

Barriers protect capital; they do not create winning trades. No barrier
can produce a 100% win rate — markets are uncertain, costs turn small
wins into losses, and gap moves can jump through stops.

This is a positional (multi-day) strategy, not intraday. Past performance
is not a guarantee of future results.
"""
from typing import Optional

import pandas as pd

from indian_costs import IndianCostModel, Segment, ProductType

# Robust universe from 40-stock scan: net>0, latest 3y block>0, and
# >=3 of 4 blocks positive. Selected on 2016-2026 data — re-validate on
# new data before live use (in-sample selection caveat).
ROBUST_UNIVERSE = ['RELIANCE', 'INFY', 'LT', 'HINDUNILVR', 'SUNPHARMA',
                   'MARICO', 'VEDL', 'TITAN', 'TATASTEEL', 'KOTAKBANK',
                   'AXISBANK', 'DIVISLAB']


def rsi(series: pd.Series, period: int = 2) -> pd.Series:
    """Wilder RSI."""
    delta = series.diff()
    avg_gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, float('nan'))
    return 100 - 100 / (1 + rs)


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add rsi2 and sma200 columns to an OHLC dataframe."""
    df = df.copy()
    df['rsi2'] = rsi(df['Close'])
    df['sma200'] = df['Close'].rolling(200).mean()
    return df


def backtest(df: pd.DataFrame, capital: float = 20000.0,
             risk_pct: float = 0.02, stop_pct: float = 0.05,
             max_hold: int = 10, rsi_entry: float = 10,
             rsi_exit: float = 50,
             max_daily_loss_pct: Optional[float] = 0.05,
             max_drawdown_pct: Optional[float] = 0.20) -> dict:
    """Backtest the strategy on a daily OHLC dataframe.

    Returns {'trades': [...], 'summary': {...}}. Each trade carries
    signal_date (close that generated the signal) and entry_date (next
    open) so same-day execution / lookahead can be audited.

    Barriers use realized (closed-trade) equity. max_daily_loss_pct
    blocks new entries for the rest of a losing day; max_drawdown_pct
    halts all further entries once the realized drawdown from peak
    equity breaches the limit.
    """
    df = compute_indicators(df).reset_index()
    n = len(df)
    cost_model = IndianCostModel(product=ProductType.NRML)
    trades = []
    pos = None
    pending = False
    pending_signal_date = None

    current_date = None
    day_realized = 0.0
    cumulative_net = 0.0
    peak_equity = capital
    halted = False

    def close_trade(p, exit_px):
        nonlocal cumulative_net, peak_equity, day_realized
        p['exit'] = exit_px
        g = (p['exit'] - p['entry']) * p['qty']
        c = cost_model.round_trip_cost(
            segment=Segment.EQUITY, entry_price=p['entry'],
            exit_price=p['exit'], quantity=p['qty']).total
        p['gross'] = g
        p['costs'] = c
        p['net'] = g - c
        trades.append(p)
        cumulative_net += p['net']
        day_realized += p['net']
        peak_equity = max(peak_equity, capital + cumulative_net)

    for i in range(1, n):
        bar = df.iloc[i]
        date_str = str(bar['Date'])[:10]
        if current_date is not None and date_str != current_date:
            current_date = date_str
            day_realized = 0.0
        elif current_date is None:
            current_date = date_str

        if pos is None and not pending:
            if halted:
                continue
            if (max_daily_loss_pct is not None
                    and day_realized <= -max_daily_loss_pct * capital):
                continue
            if (max_drawdown_pct is not None
                    and peak_equity - (capital + cumulative_net)
                    >= max_drawdown_pct * capital):
                halted = True
                continue
            if (bar['rsi2'] <= rsi_entry and bar['Close'] < bar['sma200']
                    and i + 1 < n):
                pending = True
                pending_signal_date = date_str
        elif pos is None and pending:
            entry = float(bar['Open'])
            qty = int((capital * risk_pct) / (entry * stop_pct))
            qty = min(qty, int(capital * 0.5 / entry))
            if qty >= 1:
                pos = {
                    'entry': entry, 'qty': qty,
                    'sl': entry * (1 - stop_pct),
                    'entry_i': i, 'entry_date': date_str,
                    'signal_date': pending_signal_date,
                    'year': int(pd.Timestamp(bar['Date']).year),
                }
            pending = False
            pending_signal_date = None
        elif pos is not None:
            exit_px = None
            if bar['Low'] <= pos['sl']:
                exit_px = pos['sl']
            elif bar['rsi2'] >= rsi_exit and i + 1 < n:
                exit_px = float(df.iloc[i + 1]['Open'])
            if exit_px is None and i - pos['entry_i'] >= max_hold:
                exit_px = float(bar['Close'])
            if exit_px is not None:
                close_trade(pos, exit_px)
                pos = None

    if pos is not None:
        close_trade(pos, float(df.iloc[-1]['Close']))

    curve = [capital]
    wins = 0
    gross = costs_total = 0.0
    for t in trades:
        gross += t['gross']
        costs_total += t['costs']
        if t['net'] > 0:
            wins += 1
        curve.append(curve[-1] + t['net'])

    peak, max_dd = capital, 0.0
    for v in curve:
        peak = max(peak, v)
        max_dd = max(max_dd, peak - v)

    n_trades = len(trades)
    net = gross - costs_total
    summary = {
        'trades': n_trades,
        'win_rate': round(wins / n_trades * 100, 1) if n_trades else 0.0,
        'gross_pnl': round(gross, 2),
        'total_costs': round(costs_total, 2),
        'net_pnl': round(net, 2),
        'max_drawdown': round(max_dd, 2),
        'return_pct': round(net / capital * 100, 2),
        'halted': halted,
    }
    return {'trades': trades, 'summary': summary}


def block_report(trades: list, block_years: int = 3) -> dict:
    """Net P&L per multi-year block, for consistency validation."""
    blocks: dict[int, float] = {}
    for t in trades:
        b = (t['year'] - 2016) // block_years
        blocks[b] = round(blocks.get(b, 0.0) + t['net'], 2)
    return dict(sorted(blocks.items()))


def load_daily(symbol: str, period: str = '10y') -> Optional[pd.DataFrame]:
    """Download daily OHLCV for an NSE symbol via yfinance (.NS suffix
    optional). Returns None on failure."""
    try:
        import yfinance as yf
        sym = symbol if symbol.endswith('.NS') else f'{symbol}.NS'
        df = yf.download(sym, interval='1d', period=period, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df.dropna() if len(df) else None
    except Exception:
        return None

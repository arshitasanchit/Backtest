from typing import Iterable

from .models import Trade


def compute_metrics(trades: Iterable[Trade]) -> dict:
    rows = list(trades)
    net_values = [row.net_pnl for row in rows]
    gross_values = [row.gross_pnl for row in rows]
    wins = sum(value > 0 for value in net_values)
    losses = sum(value < 0 for value in net_values)
    gross_profit = sum(value for value in net_values if value > 0)
    gross_loss = -sum(value for value in net_values if value < 0)
    cumulative = 0.0
    peak = 0.0
    max_drawdown = 0.0
    for value in net_values:
        cumulative += value
        peak = max(peak, cumulative)
        max_drawdown = max(max_drawdown, peak - cumulative)
    return {
        "trades": len(rows),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": 100 * wins / len(rows) if rows else 0.0,
        "gross_win_rate_pct": 100 * sum(value > 0 for value in gross_values) / len(rows) if rows else 0.0,
        "net_pnl": sum(net_values),
        "gross_pnl": sum(gross_values),
        "fees": sum(row.fees for row in rows),
        "worst_trade": min(net_values) if net_values else 0.0,
        "max_drawdown": max_drawdown,
        "profit_factor": gross_profit / gross_loss if gross_loss else None,
    }

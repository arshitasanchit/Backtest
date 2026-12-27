from .metrics import compute_metrics
from .models import Trade


def _close(actual, expected, tolerance=0.01):
    if actual is None or expected is None:
        return None
    return abs(actual - expected) <= tolerance


def validate_published_backtest(detail: dict, published_after_costs: float | None = None) -> dict:
    entry = detail.get("entry") or {}
    result = detail.get("result") or {}
    stats = result.get("stats") or {}
    rows = result.get("tr") or []
    symbol = entry.get("symbol") or "NIFTY"
    trades = [
        Trade("published", row[0], row[1], symbol, 1, float(row[2]))
        for row in rows
    ]
    metrics = compute_metrics(trades)

    charges = detail.get("charges") or {}
    orders = charges.get("orders") or []
    orders_total = charges.get("orders_total")
    brokerage_per_order = charges.get("brokerage_per_order")
    slippage = charges.get("slippage") or {}
    taxes_total = charges.get("taxes_total")
    gross_pnl = stats.get("total_pnl")

    brokerage_total = None
    legacy_after_costs = None
    full_after_costs = None
    if orders_total is not None and brokerage_per_order is not None:
        brokerage_total = orders_total * brokerage_per_order
        if gross_pnl is not None and slippage.get("measured_total") is not None:
            legacy_after_costs = gross_pnl - brokerage_total - slippage["measured_total"]
            full_after_costs = legacy_after_costs - (taxes_total or 0)

    checks = {
        "trade_count_matches": len(rows) == stats.get("trades") == result.get("n_trades"),
        "wins_match": metrics["wins"] == stats.get("wins"),
        "losses_match": metrics["losses"] == stats.get("losses"),
        "gross_pnl_matches": _close(metrics["gross_pnl"], gross_pnl),
        "win_rate_matches": _close(metrics["win_rate_pct"], stats.get("strike_rate")),
        "orders_total_matches": orders_total == sum(orders) if orders else None,
        "tax_total_matches": _close(taxes_total, sum(charges.get("tax") or []), 1.0),
        "slippage_total_matches": _close(
            slippage.get("measured_total"),
            slippage.get("per_fill", 0) * slippage.get("fills", 0),
            1.0,
        ),
        "published_after_matches_legacy": _close(published_after_costs, legacy_after_costs),
    }

    return {
        "strategy": entry.get("id"),
        "window": result.get("window"),
        "metrics": metrics,
        "published_stats": stats,
        "costs": {
            "orders_total": orders_total,
            "brokerage_per_order": brokerage_per_order,
            "brokerage_total": brokerage_total,
            "slippage_total": slippage.get("measured_total"),
            "taxes_total": taxes_total,
            "legacy_after_costs": legacy_after_costs,
            "full_after_costs": full_after_costs,
            "published_after_costs": published_after_costs,
        },
        "checks": checks,
        "all_checks_pass": all(value for value in checks.values() if value is not None),
    }

from .common import IncompleteRuleError


def evaluate_visible_invariant(top10_price_rate: float, breadth_pct: float, volume_ratio: float) -> bool:
    return abs(top10_price_rate) >= 0.05 and breadth_pct >= 60 and volume_ratio >= 2.5


def backtest_bhairava(*args, **kwargs):
    raise IncompleteRuleError(
        "Bhairava backtest is blocked: complete post_surge/Omega direction rules, warmup/lookback, "
        "entry/exit execution semantics, raw constituent data, option chains, fills and costs are required."
    )

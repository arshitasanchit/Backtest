from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Quote:
    timestamp: str
    underlying: str
    expiry: str
    strike: float
    option_type: str
    bid: Optional[float] = None
    ask: Optional[float] = None
    last: Optional[float] = None
    oi: float = 0
    volume: int = 0
    delta: Optional[float] = None
    iv: Optional[float] = None

    def __post_init__(self) -> None:
        if self.option_type not in {"CE", "PE"}:
            raise ValueError("option_type must be CE or PE")
        if self.strike <= 0:
            raise ValueError("strike must be positive")
        if self.bid is not None and self.bid < 0 or self.ask is not None and self.ask < 0:
            raise ValueError("prices cannot be negative")
        if self.bid is None and self.ask is None and self.last is None:
            raise ValueError("a price is required")
        if self.oi < 0 or self.volume < 0:
            raise ValueError("oi and volume cannot be negative")

    @property
    def mid(self) -> float:
        if self.bid is not None and self.ask is not None:
            return (self.bid + self.ask) / 2
        if self.last is not None:
            return self.last
        raise ValueError("mid requires bid/ask or last price")


@dataclass(frozen=True)
class ChainSnapshot:
    timestamp: str
    underlying: str
    expiry: str
    spot: float
    quotes: tuple[Quote, ...]
    forward: Optional[float] = None

    def __post_init__(self) -> None:
        if self.spot <= 0:
            raise ValueError("spot must be positive")
        if self.forward is not None and self.forward <= 0:
            raise ValueError("forward must be positive")
        if not self.quotes:
            raise ValueError("snapshot must contain quotes")

    @property
    def atm(self) -> float:
        return self.forward if self.forward is not None else self.spot


@dataclass(frozen=True)
class Trade:
    strategy: str
    entry_time: str
    exit_time: str
    symbol: str
    quantity: int
    gross_pnl: float
    fees: float = 0.0

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if self.fees < 0:
            raise ValueError("fees cannot be negative")

    @property
    def net_pnl(self) -> float:
        return self.gross_pnl - self.fees

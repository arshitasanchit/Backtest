from dataclasses import dataclass

from ..models import ChainSnapshot, Quote, Trade


class IncompleteRuleError(RuntimeError):
    pass


@dataclass(frozen=True)
class EntryLeg:
    role: str
    quote: Quote
    quantity: int


@dataclass(frozen=True)
class EntrySelection:
    legs: tuple[EntryLeg, ...]
    metadata: dict


def settle_selection(selection: EntrySelection, exit_snapshot: ChainSnapshot, strategy: str, fees: float = 0.0) -> Trade:
    gross_pnl = 0.0
    for leg in selection.legs:
        matches = [
            quote
            for quote in exit_snapshot.quotes
            if quote.option_type == leg.quote.option_type and quote.strike == leg.quote.strike
        ]
        if not matches:
            raise ValueError(f"missing exit quote for {leg.quote.option_type} {leg.quote.strike}")
        exit_quote = matches[0]
        if leg.role.startswith("short"):
            gross_pnl += (leg.quote.mid - exit_quote.mid) * leg.quantity
        else:
            gross_pnl += (exit_quote.mid - leg.quote.mid) * leg.quantity
    return Trade(
        strategy=strategy,
        entry_time=selection.metadata["entry_time"],
        exit_time=exit_snapshot.timestamp,
        symbol=selection.metadata.get("symbol", selection.legs[0].quote.underlying),
        quantity=selection.legs[0].quantity,
        gross_pnl=gross_pnl,
        fees=fees,
    )

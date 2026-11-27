"""Multi-target take-profit and trade-management calculations."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class TakeProfitPlan:
    """Validated targets and execution guidance for one trade."""

    take_profit_1: Decimal
    take_profit_2: Decimal
    take_profit_3: Decimal | None
    rr_1: Decimal
    rr_2: Decimal
    rr_3: Decimal | None
    partial_tp_allocations: tuple[Decimal, Decimal, Decimal]
    breakeven_after_tp1: bool
    trailing_after_tp2: bool
    trade_management_notes: tuple[str, ...]

    @property
    def final_target(self) -> Decimal:
        """Return the last actionable target."""
        return self.take_profit_3 or self.take_profit_2


class AdvancedTakeProfitEngine:
    """Calculate conservative structural targets around fixed R multiples."""

    _ALLOCATIONS = (Decimal("0.40"), Decimal("0.35"), Decimal("0.25"))

    def calculate(
        self,
        *,
        direction: str,
        entry: Decimal,
        stop_loss: Decimal,
        atr: Decimal,
        tp1_structure: Decimal | None = None,
        tp2_structure: Decimal | None = None,
        tp3_structure: Decimal | None = None,
    ) -> TakeProfitPlan:
        """Return TP1/TP2/TP3, using structure only when it preserves the minimum R."""
        normalized_direction = direction.upper()
        if normalized_direction not in {"BUY", "SELL"}:
            raise ValueError("direction must be BUY or SELL")
        if entry <= 0 or stop_loss <= 0 or atr <= 0:
            raise ValueError("entry, stop loss, and ATR must be positive")
        risk = abs(entry - stop_loss)
        if risk <= 0:
            raise ValueError("entry and stop loss must differ")

        sign = Decimal("1") if normalized_direction == "BUY" else Decimal("-1")
        tp1 = self._select_target(
            entry, sign, risk, tp1_structure, Decimal("0.9"), Decimal("1.2")
        )
        tp2 = self._select_target(
            entry, sign, risk, tp2_structure, Decimal("1.8"), Decimal("2.5")
        )
        tp3 = self._select_optional_target(
            entry + sign * risk * Decimal("3"), entry, sign, tp3_structure
        )
        rr1 = abs(tp1 - entry) / risk
        rr2 = abs(tp2 - entry) / risk
        rr3 = abs(tp3 - entry) / risk if tp3 is not None else None
        notes = (
            "TP1: close 40% and evaluate breakeven protection.",
            "TP2: close 35% and trail the stop behind recent M15 swings.",
            "TP3: close the remaining 25%."
            if tp3 is not None
            else "No TP3: no supporting structure was provided.",
        )
        return TakeProfitPlan(
            take_profit_1=tp1,
            take_profit_2=tp2,
            take_profit_3=tp3,
            rr_1=rr1.quantize(Decimal("0.01")),
            rr_2=rr2.quantize(Decimal("0.01")),
            rr_3=rr3.quantize(Decimal("0.01")) if rr3 is not None else None,
            partial_tp_allocations=self._ALLOCATIONS,
            breakeven_after_tp1=True,
            trailing_after_tp2=True,
            trade_management_notes=notes,
        )

    @staticmethod
    def _select_target(
        entry: Decimal,
        sign: Decimal,
        risk: Decimal,
        structure: Decimal | None,
        minimum_rr: Decimal,
        maximum_rr: Decimal,
    ) -> Decimal:
        theoretical = entry + sign * (
            risk if maximum_rr < Decimal("1.5") else risk * Decimal("2")
        )
        if structure is None:
            return theoretical
        distance = (structure - entry) * sign
        if risk * minimum_rr <= distance <= risk * maximum_rr:
            return structure
        return theoretical

    @staticmethod
    def _select_optional_target(
        theoretical: Decimal,
        entry: Decimal,
        sign: Decimal,
        structure: Decimal | None,
    ) -> Decimal | None:
        if (
            structure is None
            or (structure - entry) * sign < (theoretical - entry) * sign
        ):
            return None
        return structure

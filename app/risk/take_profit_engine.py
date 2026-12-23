"""Multi-target take-profit and trade-management calculations."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

import pandas as pd

from app.analysis.market_structure import confirmed_swings
from app.risk.plan import round_price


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
    breakeven_mode: str = "TP1"
    breakeven_after_tp2: bool = False

    @property
    def final_target(self) -> Decimal:
        """Return the last actionable target."""
        return self.take_profit_3 or self.take_profit_2


class AdvancedTakeProfitEngine:
    """Calculate conservative structural targets around fixed R multiples."""

    _ALLOCATIONS = (Decimal("0.40"), Decimal("0.35"), Decimal("0.25"))

    def __init__(
        self,
        *,
        breakeven_mode: str = "TP2",
        allocations: tuple[Decimal, Decimal, Decimal] | None = None,
    ) -> None:
        normalized_mode = breakeven_mode.strip().upper()
        if normalized_mode not in {"TP1", "TP2", "NONE"}:
            raise ValueError("breakeven_mode must be TP1, TP2, or NONE")
        effective_allocs = allocations or self._ALLOCATIONS
        if (
            len(effective_allocs) != 3
            or any(not a.is_finite() or a <= 0 for a in effective_allocs)
            or sum(effective_allocs) != Decimal("1")
        ):
            raise ValueError(
                "allocations must contain three positive values summing to 1"
            )
        self.breakeven_mode = normalized_mode
        self._allocations = effective_allocs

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
        return self._build_plan(entry, risk, tp1, tp2, tp3)

    def calculate_structural(
        self,
        *,
        direction: str,
        entry: Decimal,
        stop_loss: Decimal,
        tick_size: Decimal,
        h1: pd.DataFrame,
        m15: pd.DataFrame,
        as_of: datetime,
        spread: Decimal = Decimal("0"),
    ) -> TakeProfitPlan | None:
        """Two exits: 1R and the nearest unbroken, confirmed H1 swing.

        No artificial extension, no distant alternative when the first level
        is too close, and no unclosed candles in the structural evidence.
        """
        if direction not in {"BUY", "SELL"}:
            return None
        sign = Decimal("1") if direction == "BUY" else Decimal("-1")
        if any(not x.is_finite() or x <= 0 for x in (entry, stop_loss, tick_size)):
            return None
        risk = (entry - stop_loss) * sign
        if not spread.is_finite() or spread < 0:
            return None
        if risk <= 0 or as_of.tzinfo is None:
            return None
        frames: list[pd.DataFrame] = []
        for frame, minutes in ((h1, 60), (m15, 15)):
            if (
                not isinstance(frame.index, pd.DatetimeIndex)
                or frame.index.tz is None
                or not frame.index.is_unique
                or not frame.index.is_monotonic_increasing
                or not {"high", "low", "is_complete"}.issubset(frame.columns)
            ):
                return None
            closed = frame.loc[
                (frame.index <= pd.Timestamp(as_of) - pd.Timedelta(minutes=minutes))
                & frame["is_complete"].eq(True)
            ]
            assert isinstance(closed, pd.DataFrame)
            if closed.empty or closed[["high", "low"]].isna().any().any():
                return None
            frames.append(closed)
        closed_h1, closed_m15 = frames
        column = "high" if direction == "BUY" else "low"
        swings = confirmed_swings(closed_h1)
        candidates = []
        for confirmed_at, raw in swings[f"confirmed_swing_{column}"].dropna().items():
            level = Decimal(str(raw))
            if not level.is_finite() or level <= 0 or (level - entry) * sign <= 0:
                continue
            # Confirmation is recorded at the opening timestamp of the last
            # confirming H1 candle; its evidence exists only at that close.
            assert isinstance(confirmed_at, pd.Timestamp)
            confirmed_close = confirmed_at + pd.Timedelta(hours=1)
            later_h1 = closed_h1.loc[closed_h1.index >= confirmed_close, column]
            later_m15 = closed_m15.loc[closed_m15.index >= confirmed_close, column]
            if any(
                (Decimal(str(value)) - level) * sign >= 0
                for value in (*later_h1, *later_m15)
            ):
                continue
            candidates.append((level, confirmed_close))
        if not candidates:
            return None
        level, confirmed_close = min(
            candidates, key=lambda item: (item[0] - entry) * sign
        )
        tp1 = round_price(entry + sign * risk, tick_size, up=direction == "SELL")
        # H1/M15 candles are Bid; SELL exits touch Ask. Estimate using
        # the observed spread rather than demanding a break below support.
        target_quote = level + spread if direction == "SELL" else level
        if target_quote <= 0:
            return None
        tp2 = round_price(target_quote, tick_size, up=direction == "SELL")
        # Fixed conservative reachability limit, not optimized using outcomes.
        if (tp2 - tp1) * sign <= 0 or (tp2 - entry) * sign > risk * 5:
            return None
        plan = self._build_plan(entry, risk, tp1, tp2, None)
        return replace(
            plan,
            trade_management_notes=(
                *plan.trade_management_notes,
                f"H1 confirmed swing: {level}; confirmed close: "
                f"{confirmed_close.isoformat()}; nearest untouched level.",
            ),
        )

    def _build_plan(
        self,
        entry: Decimal,
        risk: Decimal,
        tp1: Decimal,
        tp2: Decimal,
        tp3: Decimal | None,
    ) -> TakeProfitPlan:
        rr1 = abs(tp1 - entry) / risk
        rr2 = abs(tp2 - entry) / risk
        rr3 = abs(tp3 - entry) / risk if tp3 is not None else None
        allocations = (
            self._allocations
            if tp3 is not None
            else (
                self._allocations[0],
                self._allocations[1] + self._allocations[2],
                Decimal("0"),
            )
        )
        tp1_pct = allocations[0] * 100
        tp2_pct = allocations[1] * 100
        tp3_pct = allocations[2] * 100
        be_note_tp1 = (
            " and move stop loss to breakeven."
            if self.breakeven_mode == "TP1"
            else " and keep initial stop loss intact (no premature BE)."
        )
        be_note_tp2 = (
            " (final exit)."
            if tp3 is None
            else " and move stop to entry, then trail confirmed three-bar M15 swings."
            if self.breakeven_mode == "TP2"
            else " and trail confirmed three-bar M15 swings."
        )
        notes = (
            f"TP1: close {tp1_pct}%{be_note_tp1}",
            f"TP2: close {tp2_pct}%{be_note_tp2}",
            f"TP3: close the remaining {tp3_pct}%."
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
            partial_tp_allocations=allocations,
            breakeven_after_tp1=self.breakeven_mode == "TP1",
            trailing_after_tp2=tp3 is not None,
            trade_management_notes=notes,
            breakeven_mode=self.breakeven_mode,
            breakeven_after_tp2=self.breakeven_mode == "TP2",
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

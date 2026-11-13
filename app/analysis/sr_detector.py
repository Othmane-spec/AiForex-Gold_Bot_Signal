"""Support, resistance, and consolidation zone detection without look-ahead bias."""

from dataclasses import dataclass
from decimal import Decimal
import pandas as pd

from app.analysis.market_structure import confirmed_swings


@dataclass(frozen=True, slots=True)
class SupportResistanceZone:
    """Consolidated support or resistance price zone."""

    level_type: str  # "SUPPORT" or "RESISTANCE"
    price_level: float  # Central price of the zone
    price_min: float
    price_max: float
    touches: int  # Number of swings/touches confirming the zone
    timeframe: str


@dataclass(frozen=True, slots=True)
class ConsolidationZone:
    """Detected price consolidation/range zone."""

    high: float
    low: float
    midpoint: float
    range_span: float
    start_index: int
    duration_bars: int
    is_active: bool


def detect_sr_zones(
    data: pd.DataFrame,
    timeframe: str = "H1",
    atr_tolerance_multiplier: float = 0.35,
    min_touches: int = 1,
) -> tuple[SupportResistanceZone, ...]:
    """Cluster confirmed swing highs and lows into support and resistance zones."""
    if len(data) < 10 or not {"high", "low", "close"}.issubset(data.columns):
        return ()

    swings = confirmed_swings(data)
    high_points = swings.loc[swings["swing_high"], "confirmed_swing_high"].dropna().tolist()
    low_points = swings.loc[swings["swing_low"], "confirmed_swing_low"].dropna().tolist()

    if not high_points and not low_points:
        return ()

    # Estimate rough tolerance from recent high-low span if ATR not provided
    recent_range = (data["high"].iloc[-20:] - data["low"].iloc[-20:]).mean()
    tolerance = max(float(recent_range) * atr_tolerance_multiplier, 0.0001)

    zones: list[SupportResistanceZone] = []

    # Cluster resistance levels
    for high in high_points:
        matched = False
        new_zones = []
        for z in zones:
            if z.level_type == "RESISTANCE" and abs(z.price_level - high) <= tolerance:
                # Update zone
                new_touches = z.touches + 1
                new_min = min(z.price_min, high)
                new_max = max(z.price_max, high)
                new_level = (z.price_level * z.touches + high) / new_touches
                new_zones.append(
                    SupportResistanceZone(
                        level_type="RESISTANCE",
                        price_level=round(new_level, 5),
                        price_min=round(new_min, 5),
                        price_max=round(new_max, 5),
                        touches=new_touches,
                        timeframe=timeframe,
                    )
                )
                matched = True
            else:
                new_zones.append(z)
        zones = new_zones
        if not matched:
            zones.append(
                SupportResistanceZone(
                    level_type="RESISTANCE",
                    price_level=round(high, 5),
                    price_min=round(high - tolerance * 0.5, 5),
                    price_max=round(high + tolerance * 0.5, 5),
                    touches=1,
                    timeframe=timeframe,
                )
            )

    # Cluster support levels
    for low in low_points:
        matched = False
        new_zones = []
        for z in zones:
            if z.level_type == "SUPPORT" and abs(z.price_level - low) <= tolerance:
                new_touches = z.touches + 1
                new_min = min(z.price_min, low)
                new_max = max(z.price_max, low)
                new_level = (z.price_level * z.touches + low) / new_touches
                new_zones.append(
                    SupportResistanceZone(
                        level_type="SUPPORT",
                        price_level=round(new_level, 5),
                        price_min=round(new_min, 5),
                        price_max=round(new_max, 5),
                        touches=new_touches,
                        timeframe=timeframe,
                    )
                )
                matched = True
            else:
                new_zones.append(z)
        zones = new_zones
        if not matched:
            zones.append(
                SupportResistanceZone(
                    level_type="SUPPORT",
                    price_level=round(low, 5),
                    price_min=round(low - tolerance * 0.5, 5),
                    price_max=round(low + tolerance * 0.5, 5),
                    touches=1,
                    timeframe=timeframe,
                )
            )

    filtered = [z for z in zones if z.touches >= min_touches]
    return tuple(sorted(filtered, key=lambda z: z.price_level))


def detect_consolidation_zone(
    data: pd.DataFrame,
    lookback_bars: int = 20,
    max_atr_multiple: float = 2.5,
) -> ConsolidationZone | None:
    """Detect if the market is currently in a consolidation/range zone over recent bars."""
    if len(data) < lookback_bars:
        return None

    recent = data.iloc[-lookback_bars:]
    highest = float(recent["high"].max())
    lowest = float(recent["low"].min())
    span = highest - lowest
    avg_candle_range = float((recent["high"] - recent["low"]).mean())

    if avg_candle_range <= 0:
        return None

    # In consolidation, total range is relatively compact compared to single bar volatility
    if span <= avg_candle_range * max_atr_multiple:
        midpoint = (highest + lowest) / 2.0
        return ConsolidationZone(
            high=round(highest, 5),
            low=round(lowest, 5),
            midpoint=round(midpoint, 5),
            range_span=round(span, 5),
            start_index=len(data) - lookback_bars,
            duration_bars=lookback_bars,
            is_active=True,
        )
    return None

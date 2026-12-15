"""XAUUSD pip calculation, duration formatting, and timezone boundary helpers."""

from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

# For XAUUSD (standard 2-decimal quote, point = 0.01), 1 pip = 0.10 USD (10 points).
DEFAULT_XAUUSD_POINT = Decimal("0.01")
DEFAULT_XAUUSD_PIP_SIZE = Decimal("0.10")


def xauusd_pip_size(point: Decimal | None = None) -> Decimal:
    """Return the price increment corresponding to 1 pip for XAUUSD."""
    if point is None or point <= 0:
        return DEFAULT_XAUUSD_PIP_SIZE
    # Standard XAUUSD: 0.01 point -> 0.10 pip; 0.001 point -> 0.10 pip
    if point <= Decimal("0.001"):
        return Decimal("0.10")
    return (point * Decimal("10")).quantize(Decimal("0.0001"))


def calculate_pips(
    direction: str,
    entry_price: Decimal,
    exit_or_current_price: Decimal,
    *,
    point: Decimal | None = None,
    symbol: str = "XAUUSD",
) -> Decimal:
    """Calculate signed pips using the instrument's quote convention."""
    if symbol.startswith("XAU"):
        pip_size = xauusd_pip_size(point)
    else:
        pip_size = Decimal("0.01") if symbol.endswith("JPY") else Decimal("0.0001")
    upper_dir = direction.strip().upper()
    if upper_dir == "BUY":
        move = exit_or_current_price - entry_price
    elif upper_dir == "SELL":
        move = entry_price - exit_or_current_price
    else:
        raise ValueError(f"unsupported direction for pip calculation: {direction}")
    return (move / pip_size).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def calculate_net_pips(
    gross_pips: Decimal,
    *,
    spread_pips: Decimal = Decimal("0"),
    commission_pips: Decimal = Decimal("0"),
    swap_pips: Decimal = Decimal("0"),
) -> Decimal:
    """Subtract spread, commission, and swap (expressed in pips) from gross pips."""
    return (gross_pips - spread_pips - commission_pips + swap_pips).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )


def format_pips(pips: Decimal) -> str:
    """Format pips with explicit sign and clean integer/decimal representation."""
    normalized = pips.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if normalized == normalized.to_integral_value():
        return f"{int(normalized):+,d}"
    return f"{normalized:+,.1f}"


def format_currency(amount: Decimal) -> str:
    """Format monetary P/L in USD with explicit sign."""
    rounded = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded >= 0:
        return f"+${rounded:,.2f}"
    return f"-${abs(rounded):,.2f}"


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def format_duration(started_at: datetime | None, ended_at: datetime | None) -> str:
    """Format human-readable duration between two timestamps."""
    if started_at is None or ended_at is None:
        return "N/A"
    total_seconds = max(
        0, int((_as_utc(ended_at) - _as_utc(started_at)).total_seconds())
    )
    days, rem = divmod(total_seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m" if (days or hours) else f"{minutes} minutes")
    return " ".join(parts)


def resolve_timezone(tz_name: str) -> tzinfo:
    """Return a validated ZoneInfo instance, falling back to UTC+1 or UTC."""
    try:
        return ZoneInfo(tz_name)
    except Exception:
        if tz_name == "Africa/Casablanca":
            return timezone(timedelta(hours=1), "Africa/Casablanca")
        try:
            return ZoneInfo("Africa/Casablanca")
        except Exception:
            return timezone(timedelta(hours=1), "Africa/Casablanca")


def local_day_utc_bounds(target_date: date, tz_name: str) -> tuple[datetime, datetime]:
    """Return [start_utc, end_utc) for a calendar date in the given timezone."""
    tz = resolve_timezone(tz_name)
    local_start = datetime.combine(target_date, time.min, tzinfo=tz)
    local_end = local_start + timedelta(days=1)
    return local_start.astimezone(UTC), local_end.astimezone(UTC)


def local_week_utc_bounds(
    anchor_date: date, tz_name: str
) -> tuple[date, date, datetime, datetime]:
    """Return (monday_date, friday_date, start_utc, end_utc) for the trading week."""
    tz = resolve_timezone(tz_name)
    monday = anchor_date - timedelta(days=anchor_date.weekday())
    friday = monday + timedelta(days=4)
    sunday_end = monday + timedelta(days=7)
    local_start = datetime.combine(monday, time.min, tzinfo=tz)
    local_end = datetime.combine(sunday_end, time.min, tzinfo=tz)
    return monday, friday, local_start.astimezone(UTC), local_end.astimezone(UTC)

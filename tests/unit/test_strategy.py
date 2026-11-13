"""Strategy-engine tests."""

from decimal import Decimal

from app.analysis.market_structure import MarketStructure
from app.strategies.base_strategy import StrategyContext
from app.strategies.strategy_engine import StrategyEngine
from app.strategies.strategy_registry import StrategyRegistry
from app.strategies.trend_pullback import TrendPullbackStrategy


def _structure(trend: str) -> MarketStructure:
    return MarketStructure(
        trend=trend,
        swing_high=Decimal("2020"),
        swing_low=Decimal("1980"),
        bos=None,
        choch=None,
        support=Decimal("1980"),
        resistance=Decimal("2020"),
        liquidity_sweep=None,
    )


def _context(**overrides: object) -> StrategyContext:
    values: dict[str, object] = {
        "symbol": "XAUUSD",
        "timeframe": "M15",
        "bid": Decimal("2000"),
        "ask": Decimal("2001"),
        "spread": Decimal("1"),
        "max_spread": Decimal("3"),
        "atr": Decimal("10"),
        "min_risk_reward": Decimal("2"),
        "h1_structure": _structure("BULLISH"),
        "m15_structure": _structure("BULLISH"),
        "m15_close": Decimal("2000"),
        "m15_pullback": True,
        "bullish_confirmation": True,
        "bearish_confirmation": False,
        "news_status": "CLEAR",
    }
    values.update(overrides)
    return StrategyContext(**values)


def _engine() -> StrategyEngine:
    return StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )


def test_bullish_pullback_produces_buy_candidate() -> None:
    result = _engine().evaluate("trend_pullback", _context())

    assert result.decision == "BUY"
    assert result.stop_loss == Decimal("1980")
    # Buy at Ask 2001, risk = 2001 - 1980 = 21, TP = 2001 + 21 * 2 = 2043
    assert result.take_profit == Decimal("2043")


def test_bearish_pullback_produces_sell_candidate() -> None:
    result = _engine().evaluate(
        "trend_pullback",
        _context(
            h1_structure=_structure("BEARISH"),
            m15_structure=_structure("BEARISH"),
            bullish_confirmation=False,
            bearish_confirmation=True,
        ),
    )

    assert result.decision == "SELL"
    # Sell at Bid 2000, risk = 2020 - 2000 = 20, TP = 2000 - 20 * 2 = 1960
    assert result.take_profit == Decimal("1960")


def test_unavailable_news_fails_closed() -> None:
    result = _engine().evaluate(
        "trend_pullback", _context(news_status="UNAVAILABLE")
    )

    assert result.decision == "NO_TRADE"
    assert "news" in result.reason


def test_conflicting_timeframes_produce_no_trade() -> None:
    result = _engine().evaluate(
        "trend_pullback", _context(m15_structure=_structure("BEARISH"))
    )

    assert result.decision == "NO_TRADE"


def test_invalid_strategy_context_is_rejected_explicitly() -> None:
    result = _engine().evaluate(
        "trend_pullback", _context(min_risk_reward=Decimal("0"))
    )

    assert result.decision == "NO_TRADE"
    assert result.reason == "invalid minimum risk/reward"

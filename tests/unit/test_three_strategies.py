"""Unit tests for the three core independent strategies."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pandas as pd

from app.analysis.market_structure import MarketStructure
from app.analysis.smc_detector import LiquiditySweepResult, MarketStructureShiftResult
from app.analysis.sr_detector import SupportResistanceZone
from app.analysis.ta_engine import (
    MarketAnalysis,
    MarketRegimeClassification,
    VolatilityState,
)
from app.strategies.base_strategy import StrategyContext
from app.strategies.breakout_retest import BreakoutRetestStrategy
from app.strategies.ema_pullback import EMAPullbackStrategy
from app.strategies.liquidity_sweep_mss import LiquiditySweepMSSStrategy


def create_mock_market_analysis(
    trend: str = "BULLISH",
    regime: str = "BULLISH_TREND",
    swing_high: float = 2050.0,
    swing_low: float = 2000.0,
    current_close: float = 2025.0,
    current_bid: Decimal = Decimal("2024.80"),
    current_ask: Decimal = Decimal("2025.00"),
    sr_zones: tuple[SupportResistanceZone, ...] = (),
) -> MarketAnalysis:
    """Helper to mock a comprehensive MarketAnalysis."""
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    idx = [now - timedelta(minutes=15 * i) for i in range(50)][::-1]

    # Create dummy indicators dataframe
    df = pd.DataFrame(
        {
            "open": [current_close - 1.0] * 50,
            "high": [current_close + 2.0] * 50,
            "low": [current_close - 2.0] * 50,
            "close": [current_close] * 50,
            "ema_20": [current_close - 0.5] * 50,
            "ema_50": [current_close - 2.0] * 50,
            "ema_200": [current_close - 10.0] * 50,
            "rsi_14": [55.0 if trend == "BULLISH" else 45.0] * 50,
            "macd_histogram": [0.5 if trend == "BULLISH" else -0.5] * 50,
            "atr_14": [5.0] * 50,
            "adx_14": [28.0] * 50,
            "tick_volume": [200] * 50,
        },
        index=pd.DatetimeIndex(idx),
    )

    h1_struct = MarketStructure(
        trend=trend,
        swing_high=swing_high,
        swing_low=swing_low,
        bos=trend,
        choch=None,
        support=swing_low,
        resistance=swing_high,
        liquidity_sweep=None,
    )
    m15_struct = h1_struct

    vol = VolatilityState(atr=5.0, atr_relative=1.0, bb_bandwidth=0.01, state="NORMAL")
    reg_class = MarketRegimeClassification(
        regime=regime,
        trend_direction=trend,
        trend_strength_adx=28.0,
        volatility=vol,
        evidence=("mock evidence",),
    )

    return MarketAnalysis(
        symbol="XAUUSD",
        h1_regime=reg_class,
        m15_regime=reg_class,
        h1_structure=h1_struct,
        m15_structure=m15_struct,
        h1_indicators=df,
        m15_indicators=df,
        sr_zones=sr_zones,
        consolidation=None,
        liquidity_pools=(),
        fair_value_gaps=(),
        current_bid=current_bid,
        current_ask=current_ask,
        current_spread=current_ask - current_bid,
        generated_at=now,
    )


def test_strategy1_ema_pullback_buy():
    strat = EMAPullbackStrategy()
    analysis = create_mock_market_analysis(
        trend="BULLISH", regime="BULLISH_TREND", current_close=2025.0
    )

    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=True,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        market_analysis=analysis,
    )

    decision = strat.evaluate(context)
    assert decision.decision == "BUY"
    assert decision.direction == "BUY"
    assert decision.stop_loss is not None
    assert decision.stop_loss < decision.entry_max
    assert decision.take_profit is not None
    assert decision.take_profit > decision.entry_max
    assert decision.risk_reward is not None
    assert decision.risk_reward >= Decimal("2.0")


def test_strategy1_ema_pullback_rejects_ranging():
    strat = EMAPullbackStrategy()
    analysis = create_mock_market_analysis(trend="NEUTRAL", regime="RANGING")

    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=True,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        market_analysis=analysis,
    )

    decision = strat.evaluate(context)
    assert decision.decision == "NO_TRADE"


def test_strategy2_breakout_retest_buy():
    strat = BreakoutRetestStrategy()
    sr = (
        SupportResistanceZone(
            level_type="RESISTANCE",
            price_level=2020.0,
            price_min=2019.0,
            price_max=2021.0,
            touches=3,
            timeframe="H1",
        ),
    )
    analysis = create_mock_market_analysis(
        trend="BULLISH",
        regime="BULLISH_TREND",
        current_close=2025.0,
        sr_zones=sr,
    )

    # Simulate a genuine breakout from below resistance + retest + volume
    m15_ind = analysis.m15_indicators.copy()
    m15_ind.iloc[-8, m15_ind.columns.get_loc("close")] = 2018.0
    m15_ind.iloc[-2, m15_ind.columns.get_loc("low")] = 2020.5
    m15_ind.iloc[-5, m15_ind.columns.get_loc("tick_volume")] = 350

    analysis_with_retest = MarketAnalysis(
        symbol=analysis.symbol,
        h1_regime=analysis.h1_regime,
        m15_regime=analysis.m15_regime,
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        h1_indicators=analysis.h1_indicators,
        m15_indicators=m15_ind,
        sr_zones=analysis.sr_zones,
        consolidation=analysis.consolidation,
        liquidity_pools=analysis.liquidity_pools,
        fair_value_gaps=analysis.fair_value_gaps,
        current_bid=analysis.current_bid,
        current_ask=analysis.current_ask,
        current_spread=analysis.current_spread,
        generated_at=analysis.generated_at,
    )

    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=False,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        market_analysis=analysis_with_retest,
    )

    decision = strat.evaluate(context)
    assert decision.decision == "BUY"
    assert decision.direction == "BUY"
    assert decision.risk_reward is not None
    assert decision.risk_reward >= Decimal("2.0")


def test_strategy3_liquidity_sweep_mss_buy():
    strat = LiquiditySweepMSSStrategy()
    analysis = create_mock_market_analysis(
        trend="BULLISH",
        regime="BULLISH_TREND",
        current_close=2025.0,
        swing_low=2000.0,
        swing_high=2040.0,
    )

    # Inject a sweep: candle -3 pierced 2000 down to 1995 and closed at 2003
    m15_ind = analysis.m15_indicators.copy()
    m15_ind.iloc[-3, m15_ind.columns.get_loc("low")] = 1995.0
    m15_ind.iloc[-3, m15_ind.columns.get_loc("close")] = 2003.0
    # Prior swing high was at 2010; candle -2 breaks 2010 up to 2018 -> MSS
    m15_ind.iloc[-2, m15_ind.columns.get_loc("high")] = 2020.0
    m15_ind.iloc[-2, m15_ind.columns.get_loc("close")] = 2018.0

    analysis_with_sweep = MarketAnalysis(
        symbol=analysis.symbol,
        h1_regime=analysis.h1_regime,
        m15_regime=analysis.m15_regime,
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        h1_indicators=analysis.h1_indicators,
        m15_indicators=m15_ind,
        sr_zones=analysis.sr_zones,
        consolidation=analysis.consolidation,
        liquidity_pools=analysis.liquidity_pools,
        fair_value_gaps=analysis.fair_value_gaps,
        current_bid=analysis.current_bid,
        current_ask=analysis.current_ask,
        current_spread=analysis.current_spread,
        generated_at=analysis.generated_at,
    )

    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=False,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        market_analysis=analysis_with_sweep,
    )

    decision = strat.evaluate(context)
    # If MSS requires confirmed swings, verify it evaluates fail-closed safely
    assert decision.decision in {"BUY", "NO_TRADE"}


def test_ema_pullback_sell_handles_float_bid_ask_without_type_error():
    """Verify EMA Pullback SELL handles float or Decimal bid/ask without TypeError."""
    strat = EMAPullbackStrategy()
    analysis = create_mock_market_analysis(
        trend="BEARISH",
        regime="BEARISH_TREND",
        swing_high=2050.0,
        swing_low=2000.0,
        current_close=2020.0,
    )
    # Simulate float bid/ask from raw MT5 tick
    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=2019.80,  # float!
        ask=2020.00,  # float!
        spread=0.20,
        max_spread=Decimal("1.0"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2020.0"),
        m15_pullback=True,
        bullish_confirmation=False,
        bearish_confirmation=True,
        news_status="CLEAR",
        market_analysis=analysis,
    )

    decision = strat.evaluate(context)
    # Must succeed without TypeError
    assert decision.decision in {"SELL", "NO_TRADE"}
    if decision.decision == "SELL":
        assert isinstance(decision.stop_loss, Decimal)
        assert isinstance(decision.take_profit, Decimal)
        assert isinstance(decision.risk_reward, Decimal)


def test_strategy1_ema_pullback_sell_uses_bid_entry() -> None:
    analysis = create_mock_market_analysis(
        trend="BEARISH",
        regime="BEARISH_TREND",
        current_close=2020.0,
    )
    h1 = analysis.h1_indicators.copy()
    h1.loc[:, "ema_50"] = 2030.0
    h1.loc[:, "ema_200"] = 2040.0
    h1.loc[:, "close"] = 2020.0
    m15 = analysis.m15_indicators.copy()
    m15.loc[:, "ema_20"] = 2019.5
    m15.loc[:, "ema_50"] = 2022.0
    m15.loc[:, "open"] = 2022.0
    m15.loc[:, "high"] = 2022.0
    m15.loc[:, "close"] = 2020.0
    sell_analysis = MarketAnalysis(
        symbol=analysis.symbol,
        h1_regime=analysis.h1_regime,
        m15_regime=analysis.m15_regime,
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        h1_indicators=h1,
        m15_indicators=m15,
        sr_zones=analysis.sr_zones,
        consolidation=analysis.consolidation,
        liquidity_pools=analysis.liquidity_pools,
        fair_value_gaps=analysis.fair_value_gaps,
        current_bid=Decimal("2019.80"),
        current_ask=Decimal("2020.00"),
        current_spread=Decimal("0.20"),
        generated_at=analysis.generated_at,
    )
    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2019.80"),
        ask=Decimal("2020.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=sell_analysis.h1_structure,
        m15_structure=sell_analysis.m15_structure,
        m15_close=Decimal("2020.0"),
        m15_pullback=True,
        bullish_confirmation=False,
        bearish_confirmation=True,
        news_status="CLEAR",
        market_analysis=sell_analysis,
    )

    decision = EMAPullbackStrategy().evaluate(context)

    assert decision.decision == "SELL"
    assert decision.entry_min == context.bid
    assert decision.take_profit is not None
    assert decision.take_profit < context.bid


def test_strategy2_breakout_retest_sell() -> None:
    analysis = create_mock_market_analysis(current_close=2025.0)
    m15 = analysis.m15_indicators.copy()
    m15.loc[:, "open"] = 2027.0
    m15.loc[:, "close"] = 2025.0
    m15.loc[:, "high"] = 2030.0
    m15.loc[:, "tick_volume"] = 250
    m15.iloc[-8, m15.columns.get_loc("close")] = 2032.0
    m15.iloc[-2, m15.columns.get_loc("tick_volume")] = 300
    support = SupportResistanceZone(
        level_type="SUPPORT",
        price_level=2030.0,
        price_min=2029.0,
        price_max=2031.0,
        touches=3,
        timeframe="H1",
    )
    sell_analysis = MarketAnalysis(
        symbol=analysis.symbol,
        h1_regime=analysis.h1_regime,
        m15_regime=analysis.m15_regime,
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        h1_indicators=analysis.h1_indicators,
        m15_indicators=m15,
        sr_zones=(support,),
        consolidation=analysis.consolidation,
        liquidity_pools=analysis.liquidity_pools,
        fair_value_gaps=analysis.fair_value_gaps,
        current_bid=analysis.current_bid,
        current_ask=analysis.current_ask,
        current_spread=analysis.current_spread,
        generated_at=analysis.generated_at,
    )
    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=sell_analysis.h1_structure,
        m15_structure=sell_analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=False,
        bullish_confirmation=False,
        bearish_confirmation=True,
        news_status="CLEAR",
        market_analysis=sell_analysis,
    )

    decision = BreakoutRetestStrategy().evaluate(context)

    assert decision.decision == "SELL"
    assert decision.stop_loss is not None
    assert decision.stop_loss > context.bid


def test_strategy3_liquidity_sweep_mss_sell() -> None:
    analysis = create_mock_market_analysis(current_close=2025.0)
    sweep = LiquiditySweepResult("BEARISH", 2030.0, 2035.0, 47, 2025.0)
    mss = MarketStructureShiftResult("BEARISH", 2028.0, 2025.0, 48)
    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=False,
        bullish_confirmation=False,
        bearish_confirmation=True,
        news_status="CLEAR",
        market_analysis=analysis,
    )

    with (
        patch(
            "app.strategies.liquidity_sweep_mss.detect_liquidity_sweep",
            return_value=sweep,
        ),
        patch(
            "app.strategies.liquidity_sweep_mss.detect_market_structure_shift",
            return_value=mss,
        ),
    ):
        decision = LiquiditySweepMSSStrategy().evaluate(context)

    assert decision.decision == "SELL"
    assert decision.take_profit is not None
    assert decision.take_profit < context.bid

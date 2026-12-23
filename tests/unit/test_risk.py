"""Risk-engine tests."""

from decimal import Decimal

from app.market_data.types import SymbolSpecification
from app.risk.risk_engine import RiskEngine
from app.risk.types import RiskContext


def _spec() -> SymbolSpecification:
    return SymbolSpecification(
        symbol="XAUUSDm",
        point=Decimal("0.01"),
        tick_size=Decimal("0.1"),
        tick_value=Decimal("10"),
        contract_size=Decimal("100"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        currency_profit="USD",
    )


def _context(**overrides: object) -> RiskContext:
    values: dict[str, object] = {
        "direction": "BUY",
        "rr_basis": "FINAL_TARGET",
        "entry_price": Decimal("2000"),
        "stop_loss": Decimal("1990"),
        "take_profit": Decimal("2020"),
        "account_equity": Decimal("10000"),
        "risk_per_trade": Decimal("0.005"),
        "max_risk_per_trade": Decimal("0.01"),
        "min_risk_reward": Decimal("2"),
        "simultaneous_trades": 0,
        "max_simultaneous_trades": 2,
        "daily_drawdown": Decimal("0.01"),
        "max_daily_drawdown": Decimal("0.02"),
        "spread": Decimal("1"),
        "max_spread": Decimal("3"),
        "symbol_specification": _spec(),
    }
    values.update(overrides)
    return RiskContext(**values)


def test_xau_position_size_uses_contract_size_and_volume_step() -> None:
    result = RiskEngine().assess(_context())

    assert result.accepted
    assert result.position_size == Decimal("0.05")
    assert result.monetary_risk == Decimal("50.0")


def test_missing_sl_and_tp_are_rejected() -> None:
    result = RiskEngine().assess(_context(stop_loss=None, take_profit=None))

    assert not result.accepted
    assert "missing stop loss" in result.reasons
    assert "missing take profit" in result.reasons


def test_excessive_spread_drawdown_and_exposure_are_rejected() -> None:
    result = RiskEngine().assess(
        _context(
            spread=Decimal("4"),
            daily_drawdown=Decimal("0.02"),
            simultaneous_trades=2,
        )
    )

    assert not result.accepted
    assert len(result.reasons) == 3


def test_invalid_rr_and_stale_prices_are_rejected() -> None:
    result = RiskEngine().assess(
        _context(
            take_profit=Decimal("2005"),
            prices_are_stale=True,
        )
    )

    assert not result.accepted
    assert "risk/reward is below configured minimum" in result.reasons
    assert "prices are stale" in result.reasons


def test_volume_below_broker_minimum_is_rejected() -> None:
    result = RiskEngine().assess(
        _context(
            account_equity=Decimal("1"),
            risk_per_trade=Decimal("0.005"),
        )
    )

    assert not result.accepted
    assert "calculated volume is below broker minimum" in result.reasons


def test_sizing_accounts_for_spread_slippage_and_commission() -> None:
    result = RiskEngine().assess(
        _context(
            spread=Decimal("1.0"),
            slippage=Decimal("0.5"),
            commission_per_lot=Decimal("7.0"),
            include_spread_in_sizing=True,
        )
    )

    assert result.accepted
    assert result.position_size == Decimal("0.04")
    assert result.monetary_risk is not None
    assert result.monetary_risk <= Decimal("50.0")


def test_invalid_broker_specification_fails_safely() -> None:
    bad_spec = SymbolSpecification(
        symbol="XAUUSDm",
        point=Decimal("0.01"),
        tick_size=Decimal("0"),
        tick_value=Decimal("1"),
        contract_size=Decimal("100"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        currency_profit="USD",
    )
    result = RiskEngine().assess(_context(symbol_specification=bad_spec))

    assert not result.accepted
    assert result.status == "REJECTED"
    assert "broker tick size and value must be positive" in result.reasons

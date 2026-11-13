"""Fallback manager independence and turn-tracking tests (DEFECT-07)."""

from app.ai.fallback_manager import FallbackManager
from tests.unit.test_ai import FakeProvider


def test_fallback_returns_primary_when_not_failed() -> None:
    primary = FakeProvider("nvidia", model="mistral-large")
    fallback = FakeProvider("openai", model="gpt-4o")
    mgr = FallbackManager(fallback)

    result = mgr.resolve(primary, primary_failed=False)
    assert result is primary


def test_fallback_returns_none_when_disabled() -> None:
    primary = FakeProvider("nvidia", model="mistral-large")
    fallback = FakeProvider("openai", model="gpt-4o")
    mgr = FallbackManager(fallback, enabled=False)

    result = mgr.resolve(primary, primary_failed=True)
    assert result is None


def test_fallback_returns_fallback_provider_on_failure() -> None:
    primary = FakeProvider("nvidia", model="mistral-large")
    fallback = FakeProvider("openai", model="gpt-4o")
    mgr = FallbackManager(fallback)

    result = mgr.resolve(primary, primary_failed=True)
    assert result is fallback


def test_same_fallback_cannot_be_assigned_twice_in_one_turn() -> None:
    """Two primaries fail; the single fallback can only cover one of them."""
    primary_a = FakeProvider("nvidia", model="mistral-large")
    primary_b = FakeProvider("nvidia", model="nemotron-3.5")
    fallback = FakeProvider("openai", model="gpt-4o")
    mgr = FallbackManager(fallback)

    result_a = mgr.resolve(primary_a, primary_failed=True)
    assert result_a is fallback

    # Second resolution in same turn — same fallback should be blocked
    result_b = mgr.resolve(primary_b, primary_failed=True)
    assert result_b is None


def test_reset_turn_allows_fallback_to_be_reassigned() -> None:
    primary = FakeProvider("nvidia", model="mistral-large")
    fallback = FakeProvider("openai", model="gpt-4o")
    mgr = FallbackManager(fallback)

    # Turn 1
    result = mgr.resolve(primary, primary_failed=True)
    assert result is fallback

    # Reset for turn 2
    mgr.reset_turn()

    # Turn 2 — same fallback should work again
    result2 = mgr.resolve(primary, primary_failed=True)
    assert result2 is fallback


def test_fallback_b_used_when_fallback_a_already_assigned() -> None:
    """When two fallbacks are configured, the second one covers the second failure."""
    primary_a = FakeProvider("nvidia", model="mistral-large")
    primary_b = FakeProvider("nvidia", model="nemotron-3.5")
    fallback_a = FakeProvider("openai", model="gpt-4o")
    fallback_b = FakeProvider("anthropic", model="claude-4")
    mgr = FallbackManager(fallback_a, fallback_provider_b=fallback_b)

    result_a = mgr.resolve(primary_a, primary_failed=True)
    assert result_a is fallback_a

    result_b = mgr.resolve(primary_b, primary_failed=True)
    assert result_b is fallback_b


def test_role_specific_fallback_takes_priority() -> None:
    primary = FakeProvider("nvidia", model="mistral-large")
    generic_fallback = FakeProvider("openai", model="gpt-4o")
    role_fallback = FakeProvider("anthropic", model="claude-4")
    mgr = FallbackManager(
        generic_fallback,
        role_fallbacks={"nvidia:mistral-large": role_fallback},
    )

    result = mgr.resolve(primary, primary_failed=True)
    assert result is role_fallback


def test_no_fallback_returns_none() -> None:
    primary = FakeProvider("nvidia", model="mistral-large")
    mgr = FallbackManager(None)

    result = mgr.resolve(primary, primary_failed=True)
    assert result is None

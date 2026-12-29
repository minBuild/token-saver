import pytest

from token_saver.policy import BUILTIN_POLICIES, Policy
from token_saver.pricing import (
    PRICES,
    Price,
    UnknownModelError,
    classifier_cost,
    estimate_cost,
    estimate_tokens,
    jev_cost,
    price_for,
    register_price,
)


def test_every_model_in_the_built_in_policies_has_a_price():
    for name in BUILTIN_POLICIES:
        for tier in Policy.builtin(name).tiers:
            assert tier.model in PRICES


def test_cost_is_list_price_times_tokens():
    assert estimate_cost("claude-opus-5-5", 1_000_000, 0) == pytest.approx(4.00)
    assert estimate_cost("claude-opus-5-5", 0, 1_000_000) == pytest.approx(20.00)
    assert estimate_cost("claude-haiku-5-5", 2_000, 800) == pytest.approx(0.0002 + 0.0004)


def test_the_current_models_have_the_official_list_prices():
    # https://platform.claude.com/docs/en/about-claude/pricing, read on PRICES_AS_OF.
    assert price_for("claude-fable-5-2") == Price(8.00, 40.00)
    assert price_for("claude-opus-5-6") == Price(4.00, 20.00)
    assert price_for("claude-sonnet-5-6") == Price(2.00, 10.00)


def test_the_ladder_gets_cheaper_as_it_goes_down():
    ladder = ["claude-fable-5-2", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]
    costs = [estimate_cost(model, 1_000, 1_000) for model in ladder]
    assert costs == sorted(costs, reverse=True)


def test_jev_is_a_rounding_error_next_to_the_calls_it_routes():
    assert jev_cost(200) == pytest.approx(0.0000084)
    # Cheaper than even the cheapest tier, and under 1% of a short Sonnet call.
    assert jev_cost(200) < estimate_cost("claude-haiku-5-5", 200, 1)
    assert jev_cost(200) < estimate_cost("claude-sonnet-5-5", 200, 300) / 100


def test_only_jev_is_billed_unless_a_classifier_price_is_given():
    assert classifier_cost("jev-1.13.0", 1_000_000) == pytest.approx(0.042)
    assert classifier_cost("clef-flash", 1_000_000) == 0.0
    assert classifier_cost("clef-flash", 1_000_000, price=0.038) == pytest.approx(0.038)
    assert classifier_cost(None, None) == classifier_cost("jev-latest", 0, price=1.0) == 0.0


def test_unknown_models_can_be_registered():
    with pytest.raises(UnknownModelError, match="register_price"):
        price_for("claude-imaginary-9")
    register_price("claude-imaginary-9", 1.0, 2.0)
    try:
        assert estimate_cost("claude-imaginary-9", 1_000_000, 1_000_000) == pytest.approx(3.0)
    finally:
        del PRICES["claude-imaginary-9"]


def test_token_estimate_is_rough_but_sane():
    assert estimate_tokens("") == 1
    assert estimate_tokens("a" * 400) == 100
    assert estimate_tokens("가" * 100) == 50
    assert estimate_tokens("Hello world, " * 10) > estimate_tokens("Hello world")

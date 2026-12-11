from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from payday.contracts import (
    Asset,
    FundingLeg,
    FundingPlan,
    LegAction,
    LiquidityQuote,
    Readiness,
    TokenAmount,
    TreasuryPolicy,
)

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
JTO = Asset(symbol="JTO", mint="jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL", decimals=9)
USDC = Asset(symbol="USDC", mint="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", decimals=6)
POLICY = TreasuryPolicy(id="p", max_share_of_holding_sold=Decimal("0.5"), max_quote_age_seconds=60)


def amt(asset: Asset, raw: int) -> TokenAmount:
    return TokenAmount(asset=asset, raw=raw)


def swap(src: int = 100, expected: int = 1_000, minimum: int = 990, age: int = 10) -> FundingLeg:
    return FundingLeg(
        action=LegAction.SWAP,
        source=amt(JTO, src),
        expected_output=amt(USDC, expected),
        min_output=amt(USDC, minimum),
        quote_evidence_id="q",
        quote_observed_at=NOW - timedelta(seconds=age),
    )


def plan(**kw: Any) -> FundingPlan:
    base: dict[str, Any] = dict(
        obligation_ids=("a", "b"),
        policy=POLICY,
        computed_at=NOW,
        readiness=Readiness.READY_WITH_SWAP,
        available=(amt(JTO, 1_000), amt(USDC, 0)),
        requirements=(amt(USDC, 990),),
        legs=(swap(),),
    )
    base.update(kw)
    return FundingPlan.model_validate(base)


def test_valid_aggregate_plan_on_guaranteed_output() -> None:
    p = plan()
    assert p.obligation_ids == ("a", "b") and p.executable is False


def test_expected_output_alone_cannot_make_a_plan_ready() -> None:
    # Expected 1,000 covers 995 but the guaranteed floor of 990 does not.
    with pytest.raises(ValidationError, match="guaranteed output"):
        plan(requirements=(amt(USDC, 995),))


def test_stale_quote_blocks_ready() -> None:
    with pytest.raises(ValidationError, match="stale"):
        plan(legs=(swap(age=61),))


def test_future_dated_quote_blocks_ready() -> None:
    with pytest.raises(ValidationError, match="stale or future"):
        plan(legs=(swap(age=-5),))


def test_reserve_cannot_be_spent() -> None:
    reserved = POLICY.model_copy(update={"reserves": (amt(JTO, 950),)})
    with pytest.raises(ValidationError, match="reserve"):
        plan(policy=reserved)


def test_share_of_holding_sold_is_capped() -> None:
    with pytest.raises(ValidationError, match="policy share"):
        plan(legs=(swap(src=600),))


def test_non_ready_plans_may_record_shortfalls() -> None:
    p = plan(readiness=Readiness.INSUFFICIENT, legs=(), shortfalls=(amt(USDC, 990),))
    assert p.shortfalls[0].raw == 990


def test_ready_requires_no_swaps_and_ready_with_swap_requires_one() -> None:
    with pytest.raises(ValidationError, match="no swaps"):
        plan(readiness=Readiness.READY)
    existing = FundingLeg(
        action=LegAction.USE_EXISTING,
        source=amt(USDC, 990),
        expected_output=amt(USDC, 990),
        min_output=amt(USDC, 990),
    )
    ok = plan(readiness=Readiness.READY, legs=(existing,), available=(amt(USDC, 990),))
    assert ok.readiness is Readiness.READY
    with pytest.raises(ValidationError, match="at least one swap"):
        plan(legs=(existing,), available=(amt(USDC, 990),))


def test_duplicate_requirement_assets_rejected() -> None:
    with pytest.raises(ValidationError, match="each asset once"):
        plan(requirements=(amt(USDC, 1), amt(USDC, 2)))


def test_funding_plan_can_never_be_executable() -> None:
    with pytest.raises(ValidationError):
        plan(executable=True)


def test_leg_floor_cannot_exceed_expected() -> None:
    with pytest.raises(ValidationError):
        swap(minimum=1_001)


def test_quote_freshness_and_floor() -> None:
    q = LiquidityQuote(
        input=amt(JTO, 100),
        output=amt(USDC, 1_000),
        min_output=amt(USDC, 995),
        price_impact=Decimal("0.0294"),
        slippage_bps=50,
        route_hops=4,
        context_slot=1,
        observed_at=NOW - timedelta(seconds=30),
        evidence_id="q",
    )
    assert q.is_fresh(NOW, 60) and not q.is_fresh(NOW, 20)
    with pytest.raises(ValidationError, match="cannot exceed"):
        LiquidityQuote.model_validate(q.model_dump() | {"min_output": amt(USDC, 1_001)})


def test_ready_plan_checks_payment_and_swap_outflows_against_caps() -> None:
    p = POLICY.model_copy(update={"spending_limits": (amt(USDC, 989),)})
    with pytest.raises(ValidationError, match="spending limit"):
        plan(policy=p)
    p = POLICY.model_copy(update={"spending_limits": (amt(JTO, 99),)})
    with pytest.raises(ValidationError, match="spending limit"):
        plan(policy=p)


def test_float_policy_inputs_require_exact_decimal_values() -> None:
    with pytest.raises(ValidationError, match="exact decimal"):
        TreasuryPolicy(id="test", max_market_deviation=0.1)

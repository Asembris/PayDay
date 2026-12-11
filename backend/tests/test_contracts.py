from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from payday.contracts import (
    Asset,
    Denomination,
    Evidence,
    FundingPlan,
    Obligation,
    ObligationStatus,
    Payee,
    PricingRule,
    Readiness,
    SourceType,
    TokenAmount,
)

NOW = datetime(2026, 12, 11, tzinfo=UTC)
JTO = Asset(symbol="JTO", mint="jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL", decimals=9)


def obligation(**kw: object) -> Obligation:
    base: dict[str, object] = dict(
        id="o",
        title="t",
        status=ObligationStatus.PROPOSED,
        payee=Payee(label="p"),
        denomination=Denomination.TOKEN,
        amount=Decimal(1),
        settlement_asset=JTO,
        evidence_ids=("e",),
    )
    base.update(kw)
    return Obligation.model_validate(base)


def test_primary_evidence_needs_locator() -> None:
    with pytest.raises(ValidationError):
        Evidence(
            id="e",
            source_type=SourceType.ONCHAIN_ACCOUNT,
            description="d",
            observed_at=NOW,
            retrieved_at=NOW,
        )


def test_derived_evidence_needs_parents() -> None:
    with pytest.raises(ValidationError):
        Evidence(
            id="e",
            source_type=SourceType.DERIVED,
            description="d",
            observed_at=NOW,
            retrieved_at=NOW,
        )


def test_naive_timestamps_rejected() -> None:
    with pytest.raises(ValidationError):
        Evidence(
            id="e",
            source_type=SourceType.MARKET_API,
            description="d",
            url="https://x",
            observed_at=datetime(2026, 1, 1),
            retrieved_at=NOW,
        )


def test_executed_requires_signature_and_time() -> None:
    with pytest.raises(ValidationError):
        obligation(status=ObligationStatus.EXECUTED)
    with pytest.raises(ValidationError):
        obligation(status=ObligationStatus.EXECUTED, executed_at=NOW)
    ok = obligation(status=ObligationStatus.EXECUTED, executed_at=NOW, execution_signature="sig")
    assert ok.status is ObligationStatus.EXECUTED


def test_only_executed_has_executed_at() -> None:
    with pytest.raises(ValidationError):
        obligation(executed_at=NOW)


def test_usd_obligation_requires_pricing_rule() -> None:
    with pytest.raises(ValidationError):
        obligation(denomination=Denomination.USD)
    o = obligation(denomination=Denomination.USD, pricing_rule=PricingRule.UNSPECIFIED)
    assert o.pricing_rule is PricingRule.UNSPECIFIED


def test_token_amount_ui_is_exact() -> None:
    assert TokenAmount(asset=JTO, raw=1).ui == Decimal("0.000000001")


def test_contracts_are_immutable() -> None:
    o = obligation()
    with pytest.raises(ValidationError):
        o.amount = Decimal(2)  # type: ignore[misc]


def test_funding_plan_can_never_be_executable() -> None:
    amt = TokenAmount(asset=JTO, raw=1)
    with pytest.raises(ValidationError):
        FundingPlan(
            obligation_id="o",
            policy_id="p",
            computed_at=NOW,
            readiness=Readiness.READY,
            required=amt,
            executable=True,
        )  # type: ignore[arg-type]


def test_amounts_from_json_strings_stay_exact() -> None:
    o = obligation(amount="2827.801435757")
    assert o.amount == Decimal("2827.801435757")

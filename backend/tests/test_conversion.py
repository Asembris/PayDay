"""Contract-level tests for protocol redemption terms and their evidence."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext

import pytest
from pydantic import ValidationError

from payday.cases import load_cases
from payday.contracts import CaseInputs, Evidence, SourceType, StakingRedemption, TokenAmount
from payday.integrations.assets import ASSETS, SOL
from payday.integrations.tiprouter import CASE_ID, TREASURY
from payday.money import to_base_units

NOW = datetime(2024, 12, 1, 22, 40, 40, tzinfo=UTC)
JITOSOL = ASSETS["JitoSOL"]


def redemption_data(*, source_fee=False):
    return {
        "stake_pool": TREASURY,
        "input": TokenAmount(asset=JITOSOL, raw=100 * 10**9),
        "gross_output": TokenAmount(asset=SOL, raw=125 * 10**9),
        "redemption_fee": TokenAmount(asset=JITOSOL if source_fee else SOL, raw=4 * 10**9),
        "net_output": TokenAmount(asset=SOL, raw=(125 if source_fee else 121) * 10**9),
        "conversion_rate": "1.3020833333333333333333333333333333333" if source_fee else "1.25",
        "observed_at": NOW,
        "available_at": NOW + timedelta(days=2),
        "rate_evidence_id": "archive.rate",
        "fee_evidence_id": "archive.fee",
        "timing_evidence_id": "archive.timing",
    }


@pytest.mark.parametrize("source_fee", [False, True])
def test_protocol_redemption_reconciles_fees_rates_and_delayed_settlement(source_fee):
    with localcontext() as context:
        context.prec = 2
        redemption = StakingRedemption.model_validate(redemption_data(source_fee=source_fee))
    assert redemption.kind == "staking_redemption"
    assert redemption.available_at - redemption.observed_at == timedelta(days=2)
    assert StakingRedemption.model_validate_json(redemption.model_dump_json()) == redemption
    assert redemption.redeemed_raw == (96 if source_fee else 100) * 10**9


@pytest.mark.parametrize(
    "field,value",
    [
        ("conversion_rate", Decimal("1.26")),
        ("conversion_rate", 1.25),
        ("redemption_fee", TokenAmount(asset=ASSETS["USDC"], raw=1)),
        ("net_output", TokenAmount(asset=SOL, raw=to_base_units("120.99", 9))),
        ("available_at", NOW - timedelta(seconds=1)),
        ("timing_evidence_id", ""),
    ],
)
def test_redemption_rejects_inconsistent_or_unsourced_terms(field, value):
    with pytest.raises(ValidationError):
        StakingRedemption.model_validate(redemption_data() | {field: value})


@pytest.mark.parametrize("source_type", [SourceType.ONCHAIN_ACCOUNT, SourceType.MARKET_API])
def test_case_requires_onchain_sources_for_redemption_terms(source_type):
    inputs = load_cases()[CASE_ID].inputs
    redemption = StakingRedemption.model_validate(redemption_data())
    refs = tuple(
        Evidence(
            id=ref,
            source_type=source_type,
            use="archive",
            locator=TREASURY,
            description="Contract fixture",
            observed_at=NOW,
            retrieved_at=NOW,
        )
        for ref in redemption.evidence_ids
    )
    data = inputs.model_dump() | {
        "staking_redemptions": (redemption,),
        "evidence": inputs.evidence + refs,
    }
    if source_type == SourceType.ONCHAIN_ACCOUNT:
        assert CaseInputs.model_validate(data).staking_redemptions == (redemption,)
    else:
        with pytest.raises(ValidationError, match="point-in-time on-chain evidence"):
            CaseInputs.model_validate(data)

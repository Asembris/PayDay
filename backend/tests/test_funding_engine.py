from datetime import timedelta
from decimal import Decimal, localcontext

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from payday.cases import load_cases
from payday.contracts import (
    CaseMode,
    HoldingsCompleteness,
    ObligationStatus,
    Readiness,
    SourceType,
    StakingRedemption,
    TreasuryPolicy,
)
from payday.funding import amount, evaluate
from payday.integrations.assets import SOL
from payday.main import app

POLICY = TreasuryPolicy(id="test")
CASES = load_cases()


def portfolio(balance, obligations):
    inputs = CASES["jip20-tiprouter-reimbursement-2025"].inputs
    holding = inputs.treasury.holdings[0].model_copy(update={"amount": amount(SOL, balance)})
    snapshot = inputs.treasury.model_copy(
        update={"holdings": (holding,), "completeness": HoldingsCompleteness.COMPLETE}
    )
    payments = tuple(
        inputs.obligations[0].model_copy(
            update={
                "id": str(i),
                "amount": amount(SOL, raw).ui,
                "status": ObligationStatus.HYPOTHETICAL,
            }
        )
        for i, raw in enumerate(obligations)
    )
    return inputs.model_copy(update={"treasury": snapshot, "obligations": payments})


@given(
    raw=st.integers(0, 10**10),
    bills=st.lists(st.integers(1, 10**9), min_size=1, max_size=5),
    reserve=st.integers(0, 10**7),
)
def test_conservation_aggregate_coverage_reserves_and_determinism(raw, bills, reserve):
    inputs = portfolio(raw, bills)
    policy = POLICY.model_copy(update={"reserves": (amount(SOL, reserve),)})
    result = evaluate(inputs, CaseMode.REPLAY, policy)
    required = sum(bills)
    fees = len(bills) * policy.fee_budget_lamports_per_operation
    covered = min(required, max(0, raw - fees - reserve))
    assert result.requirements == (amount(SOL, required),)
    assert sum(leg.min_output.raw for leg in result.legs) == covered
    assert sum(t.raw for t in result.shortfalls) == required - covered
    assert (result.readiness == Readiness.READY) == (raw >= required + reserve + fees)
    with localcontext() as ctx:
        ctx.prec = 4
        assert (
            result.model_dump_json()
            == evaluate(
                inputs.model_copy(update={"obligations": inputs.obligations[::-1]}),
                CaseMode.REPLAY,
                policy,
            ).model_dump_json()
        )
    more = evaluate(portfolio(raw + 10**9, bills), CaseMode.REPLAY, policy)
    assert sum(t.raw for t in more.shortfalls) <= required - covered


def test_two_obligations_contend_for_one_balance():
    for bills in ([600000], [700000]):
        assert (
            evaluate(portfolio(1000000, bills), CaseMode.REPLAY, POLICY).readiness
            == Readiness.READY
        )
    combined = evaluate(portfolio(1000000, [600000, 700000]), CaseMode.REPLAY, POLICY)
    assert combined.readiness == Readiness.INSUFFICIENT
    assert combined.shortfalls == (amount(SOL, 500000),)


def test_duplicate_account_and_obligation_fail_closed():
    inputs = portfolio(1000000, [1])
    with pytest.raises(ValueError, match="Duplicate obligation"):
        evaluate(
            inputs.model_copy(update={"obligations": inputs.obligations * 2}),
            CaseMode.REPLAY,
            POLICY,
        )
    duplicate = inputs.treasury.model_copy(update={"holdings": inputs.treasury.holdings * 2})
    with pytest.raises(ValueError, match="treasury account"):
        evaluate(inputs.model_copy(update={"treasury": duplicate}), CaseMode.REPLAY, POLICY)


def test_real_case_endpoint_and_fee_uncertainty():
    client = TestClient(app)
    for name, case in CASES.items():
        plan = evaluate(case.inputs, case.mode, TreasuryPolicy(id="default"))
        assert client.get(f"/api/cases/{name}/funding").json() == plan.model_dump(mode="json")
        assert plan.readiness == (
            Readiness.READY if name.startswith("jip20") else Readiness.UNDETERMINED
        )
        assert set(plan.evidence_ids) <= {e.id for e in case.inputs.evidence}
        if name.startswith("jip5"):
            assert not plan.shortfalls
            assert plan.constraint_shortfalls == (amount(SOL, 100000),)
        if name.startswith("jip41"):
            for o in case.inputs.obligations:
                assert any(o.id in f.detail and "pricing rule" in f.detail for f in plan.findings)


def test_redemption_requires_observed_rate_fee_and_timely_delivery():
    inputs = CASES["jip8-tiprouter-rent-2024"].inputs
    missing = evaluate(inputs, CaseMode.REPLAY, POLICY)
    assert not missing.requirements and any("redemption rate" in f.detail for f in missing.findings)
    # Synthetic protocol terms solely for testing the independent redemption path.
    o = inputs.obligations[0]
    ref = next(
        e
        for e in inputs.evidence
        if e.source_type.value in ("onchain_account", "onchain_transaction")
    )
    ref = ref.model_copy(
        update={
            "id": "synthetic.pool_state",
            "locator": inputs.treasury.owner,
            "source_type": SourceType.ONCHAIN_ACCOUNT,
            "observed_at": inputs.as_of,
        }
    )
    inputs = inputs.model_copy(update={"evidence": (*inputs.evidence, ref)})
    o = o.model_copy(
        update={
            "amount": Decimal(1),
            "due_at": inputs.as_of + timedelta(hours=1),
            "status": ObligationStatus.HYPOTHETICAL,
            "payee": CASES["jip20-tiprouter-reimbursement-2025"].inputs.obligations[0].payee,
        }
    )
    redemption = StakingRedemption(
        stake_pool=inputs.treasury.owner,
        input=amount(o.denomination_asset, 10**9),
        gross_output=amount(SOL, 10**9),
        net_output=amount(SOL, 10**9 - 10),
        redemption_fee=amount(SOL, 10),
        conversion_rate=Decimal(1),
        observed_at=inputs.as_of,
        available_at=o.due_at,
        rate_evidence_id=ref.id,
        fee_evidence_id=ref.id,
        timing_evidence_id=ref.id,
    )
    base = inputs.model_copy(update={"obligations": (o,), "staking_redemptions": (redemption,)})
    ready = evaluate(base, CaseMode.REPLAY, POLICY)
    assert ready.readiness == Readiness.READY_WITH_REDEMPTION
    assert ready.legs[0].min_output == redemption.net_output
    late = redemption.model_copy(update={"available_at": o.due_at + timedelta(seconds=1)})
    assert (
        evaluate(
            base.model_copy(update={"staking_redemptions": (late,)}), CaseMode.REPLAY, POLICY
        ).readiness
        == Readiness.UNDETERMINED
    )


@given(cap=st.integers(0, 1_000_000))
def test_cumulative_payment_limit_includes_all_fees(cap):
    policy = POLICY.model_copy(update={"spending_limits": (amount(SOL, cap),)})
    p = evaluate(portfolio(10**9, [200000, 300000]), CaseMode.REPLAY, policy)
    assert (p.readiness == Readiness.READY) == (cap >= 700000)
    assert sum(leg.source.raw for leg in p.legs) <= max(0, cap - 200000)
    if cap < 700000:
        assert p.readiness == Readiness.AT_RISK and any(f.rule == "spend_limit" for f in p.findings)


def test_deadline_and_governance_gate_fixed_token_requirements():
    inputs = portfolio(10**9, [100000])
    o = inputs.obligations[0]
    for changes in (
        {"due_at": inputs.as_of - timedelta(seconds=1)},
        {"status": ObligationStatus.PROPOSED},
    ):
        result = evaluate(
            inputs.model_copy(update={"obligations": (o.model_copy(update=changes),)}),
            CaseMode.REPLAY,
            POLICY,
        )
        assert result.readiness == Readiness.UNDETERMINED
        assert result.requirements == (amount(SOL, 100000),)
    closed = o.model_copy(update={"id": "closed", "status": ObligationStatus.REJECTED})
    result = evaluate(
        inputs.model_copy(update={"obligations": (o, closed)}), CaseMode.REPLAY, POLICY
    )
    assert result.readiness == Readiness.READY and result.requirements == (amount(SOL, 100000),)


def test_forum_evidence_cannot_prove_onchain_balances_or_approval():
    inputs = CASES["jip20-tiprouter-reimbursement-2025"].inputs
    forum = next(e.id for e in inputs.evidence if e.source_type == SourceType.GOVERNANCE_FORUM)
    o = inputs.obligations[0].model_copy(update={"evidence_ids": (forum,)})
    holding = inputs.treasury.holdings[0].model_copy(update={"evidence_ids": (forum,)})
    snapshot = inputs.treasury.model_copy(update={"holdings": (holding,)})
    for change in ({"obligations": (o,)}, {"treasury": snapshot}):
        plan = evaluate(inputs.model_copy(update=change), CaseMode.REPLAY, POLICY)
        assert plan.readiness == Readiness.UNDETERMINED
        assert any("lacks on-chain" in f.detail for f in plan.findings)

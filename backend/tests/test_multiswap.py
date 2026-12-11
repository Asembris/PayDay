import base64
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError
from solders.pubkey import Pubkey

from payday.config import REPO_ROOT
from payday.contracts import CaseMode, DraftPurpose, FundingPlan
from payday.funding import evaluate
from payday.funding_market import FundingInputs
from payday.simulation import SimulationReport, applicable_quotes, reconcile
from payday.transaction_tools import (
    JUP,
    PreparationError,
    Prepared,
    Receipt,
    ata,
    build_drafts,
    canonical,
    validate_plan,
)

RAW = json.loads((REPO_ROOT / "data/hardening/multiswap.json").read_bytes())
X = FundingInputs.model_validate(RAW["funding"])
P = Prepared.model_validate(RAW["prepared"])
REPORT = SimulationReport.model_validate(RAW["simulation"])
D = P.drafts[-1]
C = REPORT.checks[-1]
SELECTED = validate_plan(X, P.plan, C.rpc.observed_at)


def test_atomic_receipt_rebuilds_and_conserves_each_payment_and_route():
    assert len(SELECTED) == 2 and len(P.drafts) == len(REPORT.checks) == 1
    assert (
        build_drafts(X, P.plan, SELECTED, P.builder, P.tables, P.block, P.additional_builders)
        == P.drafts
    )
    effects = reconcile(X, P.plan, D, SELECTED, C.rpc, C.account_read, C.rent_read)
    assert effects == C.effects and REPORT.verified and not REPORT.executed
    assert effects.swap_input_raw is None and len(effects.swaps) == 2
    assert all(row.output_raw >= row.minimum_raw > 0 for row in effects.swaps)
    assert sum(row.output_raw for row in effects.swaps) == effects.swap_output_raw
    assert len(base64.b64decode(D.wire_base64)) <= 1232
    for o in X.inputs.obligations:
        dest = ata(D.fee_payer, o.settlement_asset.mint)
        treasury = next(v for v in effects.balances if v.account == dest)
        credit = next(
            v
            for v in effects.balances
            if v.account == ata(o.payee.address, o.settlement_asset.mint)
        )
        assert credit.post_raw - credit.pre_raw == int(o.amount * 10**o.settlement_asset.decimals)
        assert treasury.pre_raw + effects.swap_output_raw - effects.payment_raw == treasury.post_raw


def test_per_route_floor_cannot_be_hidden_by_aggregate_bank_proceeds():
    raw = json.loads(C.rpc.response_json)
    group = next(
        g for g in raw["value"]["innerInstructions"] if D.instructions[g["index"]].program_id == JUP
    )
    dst = ata(D.fee_payer, P.plan.requirements[0].asset.mint)
    transfer = next(
        ix["parsed"]["info"]
        for ix in group["instructions"]
        if ix.get("parsed", {}).get("info", {}).get("destination") == dst
    )
    if "amount" in transfer:
        transfer["amount"] = "1"
    else:
        transfer["tokenAmount"]["amount"] = "1"
    rpc = Receipt.capture(C.rpc.operation, C.rpc.request_json, canonical(raw))
    with pytest.raises(PreparationError, match="individual minimum"):
        reconcile(X, P.plan, D, SELECTED, rpc, C.account_read, C.rent_read)


def test_oversize_atomic_export_is_independent_only():
    original = X.inputs.obligations[0]
    obligations = tuple(
        original.model_copy(
            update={
                "id": f"synthetic-{i}",
                "amount": Decimal("12.5"),
                "payee": original.payee.model_copy(
                    update={"address": str(Pubkey.from_bytes(bytes([i + 2]) * 32))}
                ),
            }
        )
        for i in range(8)
    )
    x = X.model_copy(update={"inputs": X.inputs.model_copy(update={"obligations": obligations})})
    plan = evaluate(x.inputs, CaseMode.LIVE, x.policy, markets=x.markets, quotes=x.quotes)
    reads = validate_plan(x, plan, C.rpc.observed_at)
    drafts = build_drafts(x, plan, reads, P.builder, P.tables, P.block, P.additional_builders)
    assert len(drafts) == 2 and all(d.purpose == DraftPurpose.FUNDING_SWAP for d in drafts)
    assert all(len(applicable_quotes(d, reads)) == 1 for d in drafts)
    assert not REPORT.model_copy(update={"evidence_scope": "independent_swap_diagnostics"}).verified


def test_quote_implied_valuation_binds_counter_asset_and_age():
    for m in X.markets:
        assert m.current.executable_cross and m.check(X.inputs.as_of, X.policy) is None
        assert m.check(
            X.inputs.as_of + timedelta(seconds=X.policy.max_quote_age_seconds + 1), X.policy
        )
    changed = X.model_dump(mode="json")
    cross = changed["markets"][0]["current"]["executable_cross"]
    cross["counter_response_json"] = cross["counter_response_json"].replace(
        '"usd":', '"original":1,"usd":'
    )
    with pytest.raises(ValidationError):
        FundingInputs.model_validate(changed)


def test_first_stale_multiswap_attempt_remains_blocked():
    raw = json.loads((REPO_ROOT / "data/hardening/multiswap-blocked.json").read_bytes())
    x = FundingInputs.model_validate(raw["funding"])
    plan = evaluate(x.inputs, CaseMode.LIVE, x.policy, markets=x.markets, quotes=x.quotes)
    assert plan == FundingPlan.model_validate(raw["plan"])
    with pytest.raises(PreparationError, match="stale or future market evidence"):
        validate_plan(x, plan, x.inputs.as_of)


def test_reserved_portfolio_replays_exact_instruction_and_evidence_terms():
    from payday.simulation_demo import Scenario, verify_scenario

    r = json.loads((REPO_ROOT / "data/hardening/multiswap-reserves.json").read_bytes())
    x = FundingInputs.model_validate(r["funding"])
    scenario = Scenario(prepared=r["prepared"], result=r["simulation"])
    verify_scenario(x, scenario)
    e = scenario.result.checks[-1].effects
    assert len(e.swaps) == 2 and scenario.result.verified
    refs = {v.id: v for v in x.inputs.evidence}
    for o in x.inputs.obligations:
        assert o.payee.address in refs[o.evidence_ids[0]].description
    assert all(
        next(
            b.post_raw
            for b in e.balances
            if b.asset == r.asset.symbol
            and b.account
            in (
                x.inputs.treasury.owner,
                ata(x.inputs.treasury.owner, r.asset.mint) if r.asset.mint else None,
            )
        )
        >= r.raw
        for r in x.policy.reserves
    )

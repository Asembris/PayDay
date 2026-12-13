"""Opt-in live tests for the same typed reads used by the evidence API."""

import os
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from payday.agent.budget import NANO
from payday.agent.planner import Planner
from payday.agent.runtime import development_ledger
from payday.cases import load_cases
from payday.config import get_settings
from payday.contracts import QuoteRead
from payday.integrations.assets import ASSETS, SOL
from payday.integrations.governance import current_proposal, inserted_payload, reconcile
from payday.integrations.http import make_client
from payday.integrations.market import historical_market, quote, spot
from payday.integrations.provider import Providers
from payday.integrations.tiprouter import CASE_ID, TREASURY, replay_inputs, replay_outcome
from payday.integrations.treasury import historical_inventory, inventory

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("PAYDAY_LIVE_TESTS") != "1", reason="live tests are opt-in"),
]


@pytest.fixture
def api():
    with make_client() as client:
        yield Providers(client, get_settings())


def test_live_owner_inventory(api):
    r = inventory(api, TREASURY)
    assert r.totals and len(r.evidence) == 3 and all(e.slot for e in r.evidence)
    assert (r.snapshot.slot is None) == (len({e.slot for e in r.evidence}) > 1)


def test_live_metered_structured_tool_selection(api):
    ledger = development_ledger()
    run = f"live-test-{uuid4().hex}"
    planner = Planner(api.client, api.settings, ledger)
    decision, call = planner.choose(
        run,
        planner.planner_model,
        ["treasury"],
        "Inspect treasury holdings",
        set(),
        Decimal("0.10"),
        25,
    )
    assert decision.action == "treasury" and call.usage.output_tokens > 0
    if api.settings.llm_provider == "nvidia":
        assert call.cost_usd is None and ledger.nvidia_count(run) >= 1
    else:
        assert ledger.totals(run) == (int(call.cost_usd * NANO), 0)


def test_live_market_and_volume(api):
    r = spot(api, ASSETS["JTO"])
    assert len(r.prices) == 3 and r.volume_24h_usd > 0 and r.onchain_volume_24h_usd >= 0


def test_historical_range(api):
    cutoff = datetime(2024, 12, 1, 22, 40, 40, tzinfo=UTC)
    r = historical_market(api, ASSETS["JitoSOL"], cutoff)
    assert r.twap_7d_usd > 0 and r.volumes_24h and r.as_of == cutoff


def test_live_jupiter_exactin(api):
    r = quote(api, SOL, ASSETS["USDC"], 10**9, 50)
    assert (
        0 < r.quote.min_output.raw <= r.quote.output.raw
        and r.quote.observed_at == r.evidence.observed_at
    )
    assert r.fresh == r.quote.is_fresh(r.checked_at, 60)
    assert r.quote.route and r.quote.kind == "dex_swap"
    assert QuoteRead.model_validate_json(r.model_dump_json()) == r


def test_live_rebuild_jip8_inputs_and_held_out_outcome(api):
    case = load_cases()[CASE_ID]
    inputs = replay_inputs(api)
    assert inputs.treasury == case.inputs.treasury and inputs.obligations == case.inputs.obligations
    assert [e.id for e in inputs.evidence] == [e.id for e in case.inputs.evidence]
    assert replay_outcome(api).outcomes == case.ground_truth.outcomes


@pytest.mark.parametrize(
    "case_id,slot,proposal,address",
    [
        (
            "jip5-bug-bounty-2024",
            284701950,
            "4EGs4zsLDYNSyDyKVTTBQN4gHbNvBFPLQEQ2mBMdmkG9",
            "GRM92MuuqMSm9aAWFx929kq7NRTs1QvdngfEqZQXy7VU",
        ),
        (
            "jip20-tiprouter-reimbursement-2025",
            359739383,
            "9jxZW8LxApcqxkFvd8bGUbPyCD8faUptCc3oFqWrFtrh",
            "ERh8VtugtQcZh8HhqMJe1WabAV9o7tmQw7GAX1VRUhUG",
        ),
    ],
)
def test_m1_replay_payments_match_slot_bounded_reads(api, case_id, slot, proposal, address):
    inputs = load_cases()[case_id].inputs
    o = inputs.obligations[0]
    h = inputs.treasury.holdings[0]
    archived = historical_inventory(
        api,
        TREASURY,
        slot,
        (h.token_account,) if h.token_account else (),
        native=h.token_account is None,
    )
    assert (
        archived.snapshot.as_of == inputs.as_of and archived.snapshot.holdings[0].amount == h.amount
    )
    p = inserted_payload(api, proposal, address, slot)
    ix = p.instructions[0]
    assert ix.source == (h.token_account or TREASURY) and ix.destination == o.payee.address
    assert ix.raw == o.amount * Decimal(10) ** o.settlement_asset.decimals
    assert p.evidence.observed_at <= inputs.as_of
    current = current_proposal(api, proposal)
    assert any(
        row.address == address and row.instructions == p.instructions for row in current.payloads
    )


def test_live_governance_reconciliation(api):
    r = reconcile(
        api,
        1527,
        2,
        "9jxZW8LxApcqxkFvd8bGUbPyCD8faUptCc3oFqWrFtrh",
        "ERh8VtugtQcZh8HhqMJe1WabAV9o7tmQw7GAX1VRUhUG",
        359739383,
    )
    assert (
        r.review_required
        and r.payload_assets == ("SOL",)
        and set(r.text_assets) == {"SOL", "JitoSOL"}
    )


def test_live_funding_plan_from_current_captures(api):
    from payday.contracts import CaseMode, Readiness
    from payday.funding import evaluate
    from payday.funding_demo import capture

    example = capture(api)
    plan = evaluate(
        example.inputs,
        CaseMode.LIVE,
        example.policy,
        markets=example.markets,
        quotes=example.quotes,
    )
    assert not plan.executable
    if plan.readiness == Readiness.READY_WITH_SWAP:
        assert sum(leg.min_output.raw for leg in plan.legs) >= plan.requirements[0].raw
        assert all(
            not leg.quote_evidence_id or leg.quote_evidence_id in plan.evidence_ids
            for leg in plan.legs
        )
    else:
        assert any(not finding.passed for finding in plan.findings)


def test_unsigned_live_funding_and_policy_rejection(api):
    from payday.simulation_demo import run, verify_record

    demo = run(api)
    verify_record(demo)
    assert demo.funded.result.verified
    check = demo.funded.result.checks[-1]
    assert check.effects.payment_raw == 100_000_000 and check.simulation.succeeded
    assert check.effects.swap_output_raw >= check.effects.minimum_output_raw > 0
    # An ATA may already exist on a later live bank. Check the enabled policy against actual costs.
    capped = demo.fee_limited.result.checks[-1]
    if capped.effects:
        assert (
            capped.effects.network_fee_lamports + capped.effects.account_rent_lamports
            <= demo.fee_limited.prepared.plan.fee_budget_lamports
        )
    else:
        assert capped.blocked_code == "fee_budget"


def test_live_jito_authority_and_candidate_disposition(api):
    from payday.agent.contracts import InvestigationResult
    from payday.agent.sources import read_sources
    from payday.config import REPO_ROOT
    from payday.governance_export import authority_read, check_candidate, export_instructions

    r = InvestigationResult.model_validate_json(
        (REPO_ROOT / "data/hardening/held-one-usdc.json").read_bytes()
    )
    packet = export_instructions(r.funding_inputs, r.prepared, r.simulation, authority_read(api))
    case = load_cases()["jip20-tiprouter-reimbursement-2025"].inputs
    payload = read_sources("jip20-tiprouter-reimbursement-2025", case.as_of).payload
    check = check_candidate(api, packet, payload.proposal, payload.option, payload.index)
    assert not check.execution_authorized and not check.matches_instructions and check.blockers

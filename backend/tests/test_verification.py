import json
import os
from datetime import timedelta
from decimal import Decimal
from time import monotonic

import httpx
import pytest

from payday.agent.budget import AgentLimitError, Ledger, Usage
from payday.agent.contracts import Call, Decision, InvestigationResult
from payday.agent.investigation import investigate
from payday.agent.planner import ASTRA, Planner
from payday.agent.reporting import material, receipt_effects
from payday.agent.tools import Toolkit
from payday.agent.verification import verify
from payday.config import REPO_ROOT, Settings, get_settings
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.transaction_tools import Receipt, canonical, digest


def without_network(request):
    pytest.fail("Recorded evidence triggered network access")


def sample(name):
    file = next((REPO_ROOT / "data/investigations").glob(name + "-*.json"))
    return InvestigationResult.model_validate_json(file.read_bytes())


@pytest.fixture
def payment():
    r = sample("payment")
    with httpx.Client(transport=httpx.MockTransport(without_network)) as client:
        t = Toolkit(r.request, Providers(client, Settings()))
        t.plan, t.inputs, t.prepared, t.sim = r.plan, r.funding_inputs, r.prepared, r.simulation
        yield t


class ReviewModel:
    def __init__(self, reject_count=0):
        self.calls = 0
        self.reject_count = reject_count
        self.contexts = []

    def respond(self, run, model, instructions, context, schema, budget, remaining):
        self.calls += 1
        assert model == ASTRA and remaining > 0 and "ground_truth" not in context
        self.contexts.append(json.loads(context))
        decisions = dict.fromkeys(schema["required"], "supported")
        if self.calls <= self.reject_count:
            decisions["funding"] = "unsupported"
        return json.dumps(decisions), Call(
            model=ASTRA,
            response_id="fixture",
            latency_ms=1,
            usage=Usage(
                input_tokens=0,
                cached_tokens=0,
                write_30m=0,
                write_12h=0,
                output_tokens=0,
                reasoning_tokens=0,
            ),
            cost_usd=0,
        )


@pytest.mark.parametrize(
    ("claim_id", "changes"),
    [
        ("required", {"text": "The objective is 1000 USDC."}),
        ("receipt", {"evidence_ids": ("source.required",)}),
        ("required", {"text": "The objective is 100 PYUSD."}),
        ("funding", {"text": "The DAO has approved this transfer."}),
        ("receipt", {"text": "The transfer was broadcast and confirmed."}),
        ("receipt", {"text": "Yesterday's quote is executable now."}),
    ],
)
def test_deterministic_veto_even_if_model_accepts(payment, claim_id, changes):
    draft, _ = material(payment, audit=False)
    altered = draft.model_copy(
        update={
            "claims": tuple(
                c.model_copy(update=changes) if c.id == claim_id else c for c in draft.claims
            )
        }
    )
    model = ReviewModel()
    review, _ = verify(payment, altered, model, "test", Decimal(1), monotonic() + 10, 0)
    assert [r.claim_id for r in review.rejected] == [claim_id]
    assert review.rejected[0].rejected_claim.id == claim_id
    assert not review.model_rejected
    packet = next(e for e in model.contexts[0]["exhibits"] if e["id"] == "source.receipt")
    receipt = json.loads(packet["content"])
    assert receipt["token_rows"]["postTokenBalances"]
    quote = receipt["quote"][0]
    assert quote["input"]["asset"]["mint"] != quote["minimum_output"]["asset"]["mint"]
    assert quote["minimum_output"]["asset"] == receipt["asset"]


def test_unmodified_receipts_reconcile_and_missing_outcome_rejected(payment):
    original = payment.sim.checks[-1]
    assert receipt_effects(payment) == (original.effects, None)
    draft, _ = material(payment, audit=False)
    withheld = draft.model_copy(
        update={"claims": tuple(c for c in draft.claims if c.id != "receipt")}
    )
    review, _ = verify(payment, withheld, ReviewModel(), "r", Decimal(1), monotonic() + 10, 0)
    assert review.rejected[0].reason == "missing_claim"


def test_correct_citation_cannot_certify_fabricated_cached_balance_changes(payment):
    c = payment.sim.checks[-1]
    altered = c.effects.model_copy(update={"payment_raw": c.effects.payment_raw + 1})
    payment.sim = payment.sim.model_copy(
        update={"checks": (*payment.sim.checks[:-1], c.model_copy(update={"effects": altered}))}
    )
    with pytest.raises(AgentLimitError, match="contradict"):
        receipt_effects(payment)


def test_verification_uses_original_policy(payment):
    payment.req = payment.req.model_copy(
        update={"policy": payment.req.policy.model_copy(update={"max_slippage_bps": 1})}
    )
    with pytest.raises(AgentLimitError, match="policy"):
        material(payment, audit=True)


def test_receipt_digest_and_quote_age_checked_at_simulation_time(payment):
    c = payment.sim.checks[-1]
    corrupt = c.rpc.model_copy(update={"sha256": "0" * 64})
    payment.sim = payment.sim.model_copy(
        update={"checks": (*payment.sim.checks[:-1], c.model_copy(update={"rpc": corrupt}))}
    )
    with pytest.raises(ValueError, match="integrity"):
        receipt_effects(payment)
    stamp = c.rpc.observed_at + timedelta(seconds=payment.req.policy.max_quote_age_seconds + 1)
    later = Receipt(
        operation=c.rpc.operation,
        request_json=c.rpc.request_json,
        response_json=c.rpc.response_json,
        observed_at=stamp,
        sha256=digest(
            canonical([c.rpc.operation, stamp.isoformat(), c.rpc.request_json, c.rpc.response_json])
        ),
    )
    assert later.observed_at > c.rpc.observed_at + timedelta(
        seconds=payment.req.policy.max_quote_age_seconds
    )
    payment.sim = payment.sim.model_copy(
        update={
            "checks": (
                *payment.sim.checks[:-1],
                c.model_copy(
                    update={
                        "rpc": later,
                        "simulation": c.simulation.model_copy(
                            update={"simulated_at": later.observed_at}
                        ),
                    }
                ),
            )
        }
    )
    with pytest.raises(AgentLimitError):
        receipt_effects(payment)


def test_mismatched_policy_or_objective_cannot_be_certified(payment):
    payment.req = payment.req.model_copy(
        update={"payment": payment.req.payment.model_copy(update={"amount": Decimal("999")})}
    )
    with pytest.raises(AgentLimitError, match="objective"):
        material(payment, audit=True)


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("PAYDAY_LIVE_TESTS") != "1", reason="live tests are opt-in")
def test_live_verifier_checks_real_bank_receipt(payment):
    from uuid import uuid4

    run = uuid4().hex
    from payday.agent.runtime import development_ledger

    ledger = development_ledger()
    with make_client() as client:
        draft, _ = material(payment, audit=False)
        result, _ = verify(
            payment,
            draft,
            Planner(client, get_settings(), ledger),
            run,
            Decimal("0.75"),
            monotonic() + 45,
            0,
        )
    assert not result.rejected and result.call.usage.output_tokens > 0
    if get_settings().llm_provider == "nvidia":
        assert result.call.cost_usd is None and ledger.nvidia_count(run) >= 1
    else:
        assert ledger.totals(run) == (int(result.call.cost_usd * 10**9), 0)


@pytest.mark.parametrize(
    ("reject_count", "status", "rounds"),
    [(0, "verified", 1), (1, "verified", 2), (4, "escalated", 3)],
)
def test_graph_absorbs_corrective_instructions_and_bounds_revision(
    tmp_path, reject_count, status, rounds
):
    record = sample("jip5")
    req = record.request
    seen = []
    model = ReviewModel(reject_count)

    class Selector:
        def choose(self, run, model_name, menu, context, ids, budget, remaining):
            ctx = json.loads(context)
            action = "rebuild_report" if ctx["verification_corrections"] else "finish"
            assert action in menu and ctx["policy"] == req.policy.model_dump(mode="json")
            seen.append(ctx)
            return Decision(action=action, intent="conclude", references=()), Call(
                model=model_name,
                response_id="fixture",
                latency_ms=1,
                usage=Usage(
                    input_tokens=0,
                    cached_tokens=0,
                    write_30m=0,
                    write_12h=0,
                    output_tokens=0,
                    reasoning_tokens=0,
                ),
                cost_usd=0,
            )

    with httpx.Client(transport=httpx.MockTransport(without_network)) as client:
        t = Toolkit(req, Providers(client, Settings()))
        for action in ("governance", "treasury", "funding"):
            t.execute(Decision(action=action, intent="discover", references=()))
        emitted = []
        r = investigate(
            req,
            t,
            Selector(),
            Ledger(tmp_path / "db"),
            "offline",
            emitted.append,
            monotonic(),
            reviewer=model,
        )
    assert r.verification_status == status and len(r.reviews) == rounds
    assert (r.report is not None) == (status == "verified")
    assert sum(e.phase == "revising" for e in emitted) == rounds - 1
    assert len(seen) == rounds
    assert r.report is None or r.report.verdict == "blocked"

"""Recheck published agent traces and their spend against the release ledger, offline."""

import json
from decimal import Decimal

import pytest

from payday.agent.budget import CAP, MANIFEST, NANO, Usage
from payday.agent.contracts import InvestigationResult

RECORDS = sorted(p for p in MANIFEST.parent.glob("*.json") if p != MANIFEST)


def test_complete_expenditure_manifest():
    account = json.loads(MANIFEST.read_bytes())
    rows = account["calls"]
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        assert r["paid_nanousd"] == Usage.model_validate(r["usage"]).charge(r["model"])
        assert 0 <= r["paid_nanousd"] <= r["reserved_nanousd"]
    assert 0 < sum(r["paid_nanousd"] for r in rows) == account["paid_nanousd"] <= CAP
    assert account["held_nanousd"] == 0


@pytest.mark.parametrize("path", RECORDS, ids=lambda p: p.stem[:12])
def test_recorded_trace_has_evidence_metered_calls_and_consistent_outcome(path):
    r = InvestigationResult.model_validate_json(path.read_bytes())
    calls = [e.call for e in r.trace if e.call]
    rows = [x for x in json.loads(MANIFEST.read_bytes())["calls"] if x["run"] == r.run_id]
    assert {c.response_id for c in calls} == {x["response"] for x in rows}
    assert r.openai_cost_usd == sum(c.cost_usd for c in calls)
    assert r.openai_cost_usd == Decimal(sum(x["paid_nanousd"] for x in rows)) / NANO
    assert [e.seq for e in r.trace] == list(range(1, len(r.trace) + 1))
    seen = set()
    evidence = {ref.id for ref in r.evidence}
    for event in r.trace:
        if event.decision:
            assert set(event.decision.references) <= seen
        for observation in event.observations:
            assert set(observation.evidence_ids) <= evidence
            seen.add(observation.id)
    assert r.trace[-1].phase == "finished"
    if r.status == "blocked":
        assert r.blockers
    if r.status == "verified_simulation":
        assert r.simulation.verified and not r.simulation.executed
        assert not r.simulation.governance_authorized
        assert r.request.payment.hypothetical and len(r.attempts) > 1
        effects = r.simulation.checks[-1].effects
        assert effects.swap_output_raw >= effects.minimum_output_raw > 0
        assert effects.payment_raw == 100_000_000
        assert {q.quote.input.asset.symbol for q in r.captured_quotes} >= {"JitoSOL", "SOL"}
        actions = [e.action for e in r.trace if e.phase == "selected"]
        assert actions.index("simulate") < actions.index("diagnose") < len(actions) - 1
        assert actions[-1] == "simulate"

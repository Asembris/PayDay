"""Read the release cohort without keys, model calls or current market data."""

import json
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from payday.agent import api
from payday.agent.budget import M5_PAID, MANIFEST, NANO, Ledger, Usage
from payday.agent.contracts import InvestigationResult
from payday.agent.reporting import receipt_effects
from payday.agent.tools import Toolkit
from payday.config import REPO_ROOT, Settings
from payday.integrations.provider import Providers
from payday.main import app

ROOT = REPO_ROOT / "data/verification"
REPORTS = sorted(p for p in ROOT.glob("*-*.json") if not p.name.startswith("adversarial-"))


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem[:12])
def test_release_review_trace_and_accounting(path):
    r = InvestigationResult.model_validate_json(path.read_bytes())
    calls = [e.call for e in r.trace if e.call]
    assert sum(c.cost_usd for c in calls) == r.openai_cost_usd
    assert r.verification_status == "verified" and not r.reviews[-1].rejected
    assert all(e.run_id == r.run_id for e in r.trace)
    assert len([e for e in r.trace if e.phase == "revising"]) == len(r.reviews) - 1 <= 2
    manifest = json.loads((ROOT / "expenditure.json").read_bytes())
    rows = [row for row in manifest["calls"] if row["run"] == r.run_id]
    assert {row["response"] for row in rows} == {c.response_id for c in calls}
    if r.report.verdict == "verified_simulation":
        with httpx.Client(
            transport=httpx.MockTransport(lambda _: pytest.fail("network read"))
        ) as client:
            t = Toolkit(r.request, Providers(client, Settings()))
            t.plan, t.inputs, t.prepared, t.sim = r.plan, r.funding_inputs, r.prepared, r.simulation
            effects, error = receipt_effects(t)
        assert (
            error is None and not r.simulation.executed and not r.simulation.governance_authorized
        )
        assert effects.payment_raw == int(r.request.payment.amount * 10**6)
        assert str(effects.payment_raw) in next(
            c.text for c in r.report.claims if c.id == "receipt"
        )


def test_adversarial_results_and_fresh_release_budget(tmp_path):
    trials = json.loads(next(ROOT.glob("adversarial-*.json")).read_bytes())["trials"]
    assert len(trials) == 7
    assert all(bool(t["review"]["rejected"]) == t["intentionally_mutated"] for t in trials)
    assert all(bool(t["review"]["model_rejected"]) == t["intentionally_mutated"] for t in trials)
    costs = json.loads((ROOT / "expenditure.json").read_bytes())
    assert costs["held_nanousd"] == 0 and costs["paid_nanousd"] <= 2 * NANO
    assert all(
        Usage.model_validate(row["usage"]).charge(row["model"]) == row["paid_nanousd"]
        for row in costs["calls"]
    )
    assert sum(row["paid_nanousd"] for row in costs["calls"]) == costs["paid_nanousd"]
    db = Ledger(tmp_path / "usage.db", seed=MANIFEST)
    assert db.totals() == (M5_PAID + costs["paid_nanousd"], 0)
    assert Decimal(sum(row["paid_nanousd"] for row in costs["calls"])) / NANO < 2


def test_stream_delivers_rejection_correction_and_final_verified_report(
    monkeypatch, deployment_auth
):
    p = next(ROOT.glob("intentionally-mutated-revision-*.json"))
    r = InvestigationResult.model_validate_json(p.read_bytes())
    monkeypatch.setattr(
        api, "run_events", lambda req, deployment, lease: (item for item in (*r.trace, r))
    )
    with TestClient(app) as client:
        res = client.post(
            "/api/investigations/stream",
            json=r.request.model_dump(mode="json"),
            headers=deployment_auth,
        )
    *events, final = map(json.loads, res.text.splitlines())
    reviews = [e["review"] for e in events if e["phase"] == "reviewed"]
    assert (
        reviews[0]["model_rejected"] == ["required"]
        and reviews[0]["rejected"][0]["reason"] == "execution"
    )
    assert not reviews[1]["rejected"] and any(e["action"] == "rebuild_report" for e in events)
    assert (
        final["verification_status"] == "verified"
        and final["report"]["verdict"] == "ready_at_cutoff"
    )

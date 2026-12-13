from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from time import monotonic

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from payday.agent.budget import CAP, AgentLimitError, Ledger, Usage
from payday.agent.contracts import Call, Decision, Investigation, PaymentObjective
from payday.agent.investigation import investigate
from payday.agent.planner import SOL, Planner
from payday.agent.sources import read_sources
from payday.agent.tools import Toolkit
from payday.config import Settings
from payday.integrations.provider import Providers
from payday.main import app

USAGE = Usage(
    input_tokens=100,
    cached_tokens=10,
    write_30m=12,
    write_12h=5,
    output_tokens=20,
    reasoning_tokens=11,
)
J20 = "jip20-tiprouter-reimbursement-2025"
J41 = "jip41-subdao-strategy-2027"


def decision(action):
    return Decision(action=action, intent="discover", references=())


def test_shared_budget_atomic_across_threads_and_restarts(tmp_path):
    ledger = Ledger(tmp_path / "usage.db")

    def reserve(_):
        try:
            return ledger.reserve("shared", "gpt-6.2-astra", b"x" * 29000, 1024, Decimal(5))
        except AgentLimitError:
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        keys = [k for k in pool.map(reserve, range(24)) if k]
    assert 0 < len(keys) < 24
    assert 0 < Ledger(ledger.path).totals()[1] <= CAP
    charge = ledger.settle(keys[0], "gpt-6.2-astra", USAGE, "response")
    assert charge == (73 * 8000 + 10 * 400 + 12 * 10000 + 5 * 20000 + 20 * 40000)
    with pytest.raises(AgentLimitError):
        ledger.settle(keys[0], "gpt-6.2-astra", USAGE, "duplicate")


def test_run_limit_and_uncertain_http_response_never_release_reservation(tmp_path):
    ledger = Ledger(tmp_path / "usage.db")
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        planner = Planner(
            client,
            Settings(
                llm_provider="openai",
                openai_base_url="https://api.openai.com/v1",
                openai_api_key="test",
                openai_model=SOL,
                openai_verifier_model="gpt-6.2-astra",
            ),
            ledger,
        )
        with pytest.raises(AgentLimitError, match="budget guard"):
            planner.choose("r", SOL, ["treasury"], "", set(), Decimal("0.00001"), 10)
        assert ledger.totals() == (0, 0)
        with pytest.raises(AgentLimitError, match="503"):
            planner.choose("r", SOL, ["treasury"], "", set(), Decimal(1), 10)
        paid, held = ledger.totals()
        assert paid == 0 and held > 0


def test_unrecognized_model_fails_before_network_or_charge(tmp_path):
    ledger = Ledger(tmp_path / "usage.db")
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("network"))) as client:
        with pytest.raises(AgentLimitError, match="verified price"):
            Planner(
                client, Settings(llm_provider="openai", openai_model="different"), ledger
            ).choose("r", SOL, ["finish"], "", set(), Decimal(1), 5)
    assert ledger.totals() == (0, 0)


def offline_tools(req):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("pinned case attempted live read"))
    )
    return Toolkit(req, Providers(client, Settings()))


def test_cutoff_denies_live_actions_and_future_sources():
    t = offline_tools(Investigation(case_id=J20))
    for action in ("simulate", "market:SOL", "quote:SOL"):
        with pytest.raises(AgentLimitError, match="unavailable"):
            t.execute(decision(action))
    with pytest.raises(ValueError, match="cutoff"):
        read_sources(J20, t.case.as_of - timedelta(days=100))
    assert not any(e.use == "evaluation" for e in t.case.evidence)
    assert all(not o.notes for o in t.case.obligations)


def test_independent_transfer_reconciliation_from_archived_revision_and_payload():
    t = offline_tools(Investigation(case_id=J20))
    for action in ("payload", "forum", "compare_payload"):
        t.execute(decision(action))
    findings = [
        o
        for o in t.observations.values()
        if o.kind == "comparison" and "Settlement assets differ" in o.text
    ]
    assert findings and all(
        "JitoSOL" in o.text and "2827.801435757 SOL" in o.text for o in findings
    )
    assert all(len(o.evidence_ids) == 2 and set(o.evidence_ids) <= t.refs.keys() for o in findings)


def test_vault_is_evidence_only_and_index_is_cutoff_bounded():
    t = offline_tools(Investigation(case_id=J41))
    for action in ("external_vault", "proposal_index", "forum", "treasury", "governance"):
        t.execute(decision(action))
    left = next(o for o in t.observations.values() if o.value == 742000)
    right = next(o for o in t.observations.values() if o.kind == "external_balance")
    t.execute(decision(f"compare_balance:{left.id}:{right.id}"))
    t.execute(decision("funding"))
    assert right.value == Decimal("693249.05") and t.plan.readiness.value == "undetermined"
    assert any("0 name matches" in o.text for o in t.observations.values())
    assert all(h.token_account != t.packet.vault_account for h in t.inputs.inputs.treasury.holdings)
    assert all(e.observed_at <= t.case.as_of for e in t.refs.values())


def test_graph_limits_invalid_choices_and_emits_progress_without_facts_from_model(tmp_path):
    req = Investigation(case_id=J20, max_steps=2)

    class Invalid:
        def choose(self, run, model, menu, context, ids, budget, remaining):
            assert "ground_truth" not in context and "truth.jip20" not in context
            return decision("invent_payment"), Call(
                model=SOL, response_id="mock", latency_ms=1, usage=USAGE, cost_usd=Decimal(0)
            )

    events = []
    r = investigate(
        req,
        offline_tools(req),
        Invalid(),
        Ledger(tmp_path / "db"),
        "test",
        events.append,
        monotonic(),
    )
    assert r.status == "blocked" and "invalid" in r.blockers[0]
    assert tuple(events) == r.trace and len([e for e in events if e.phase == "selected"]) == 2
    assert not r.plan


def test_zero_time_or_step_budget_prevents_extra_calls(tmp_path):
    class Unreachable:
        def choose(self, *args):
            pytest.fail("deadline exceeded")

    req = Investigation(case_id=J41, timeout_seconds=5)
    r = investigate(
        req,
        offline_tools(req),
        Unreachable(),
        Ledger(tmp_path / "db"),
        "expired",
        lambda _: None,
        monotonic() - 10,
    )
    assert r.status == "blocked" and r.openai_cost_usd == 0


def test_api_validates_targets_budget_and_financial_units():
    with TestClient(app) as c:
        for payload in (
            {},
            {"case_id": J20, "treasury": "1" * 32},
            {"case_id": J41, "max_cost_usd": 6},
            {"case_id": J20, "max_steps": 100},
        ):
            assert c.post("/api/investigations", json=payload).status_code == 422
    with pytest.raises(ValidationError):
        PaymentObjective(
            treasury="1" * 32,
            payee="1" * 32,
            symbol="SOL",
            amount=0.123,
            deadline=datetime.now(UTC),
        )


def test_release_ledger_import_preserves_paid_and_unknown_costs(tmp_path):
    ledger = Ledger(tmp_path / "first")
    key = ledger.reserve("one", SOL, b"payload", 512, Decimal(1))
    ledger.settle(key, SOL, USAGE, "response")
    ledger.reserve("two", SOL, b"unknown", 512, Decimal(1))
    seed = tmp_path / "release.json"
    ledger.export(seed)
    for _ in range(2):
        restored = Ledger(tmp_path / "second", seed=seed)
        assert restored.totals() == ledger.totals()
        assert restored.totals("two")[1] > 0


def test_spawned_api_and_stream_return_terminal_blockers(tmp_path, monkeypatch, deployment_auth):
    import json

    monkeypatch.setenv("PAYDAY_M5_LEDGER", str(tmp_path / "test.db"))
    with TestClient(app) as client:
        payload = {"case_id": "unknown-case"}
        result = client.post("/api/investigations", json=payload, headers=deployment_auth).json()
        assert result["blockers"] == ["Unknown pinned case"]
        assert Decimal(result["openai_cost_usd"]) == 0
        stream = client.post("/api/investigations/stream", json=payload, headers=deployment_auth)
        assert "application/x-ndjson" in stream.headers["content-type"]
        event, report = map(json.loads, stream.text.splitlines())
        assert event["phase"] == "finished" and event["run_id"] == report["run_id"]
        assert report["trace"] == [event] and report["status"] == "blocked"

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from payday.agent.api import recorded
from payday.agent.budget import AgentLimitError, Ledger
from payday.agent.contracts import NVIDIA_PLANNER, NVIDIA_VERIFIER, InvestigationResult
from payday.agent.deployment import DeploymentLedger, provision
from payday.agent.planner import Planner
from payday.config import Settings


def settings(**kwargs):
    return Settings(llm_provider="nvidia", nvidia_api_key="test", nvidia_call_limit=4, **kwargs)


def reply(request, text, **changes):
    body = json.loads(request.content)
    assert request.url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test"
    assert body["response_format"]["json_schema"]["strict"] is True
    data = {
        "id": "example",
        "model": body["model"],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
    }
    return httpx.Response(200, json={**data, **changes})


VALID = '{"action":"treasury","intent":"discover","references":[]}'


def choose(planner):
    return planner.choose(
        "run", planner.planner_model, ["treasury"], "read", set(), Decimal("0.5"), 15
    )


@pytest.mark.parametrize(
    "text",
    [
        VALID.replace("treasury", "other"),
        VALID.replace("[]", '["invented"]'),
        VALID.replace("[]", "{}"),
        VALID.replace("}", ',"intent":"discover"}'),
        VALID.replace("}", ',"policy":"override"}'),
        "invalid",
    ],
)
def test_strict_nvidia_failure_retains_attempt(tmp_path, text):
    ledger = Ledger(tmp_path / "db")
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: reply(request, text))
    ) as client:
        with pytest.raises(AgentLimitError, match="Invalid NVIDIA"):
            choose(Planner(client, settings(), ledger))
    assert ledger.nvidia_count("run") == 1
    assert ledger.totals() == (0, 0)


def test_isolated_roles_retry_and_per_run_limit(tmp_path, monkeypatch):
    monkeypatch.setattr("payday.agent.nvidia.sleep", lambda _: None)
    calls = []

    def send(request):
        calls.append(json.loads(request.content)["model"])
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return reply(request, VALID)

    ledger = Ledger(tmp_path / "db")
    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        planner = Planner(client, settings(nvidia_run_limit=2), ledger)
        assert planner.verifier_model == NVIDIA_VERIFIER != planner.planner_model
        decision, call = choose(planner)
        assert decision.action == "treasury" and call.cost_usd is None
        assert call.model == NVIDIA_PLANNER and call.usage.output_tokens == 20
        with pytest.raises(AgentLimitError, match="allowance"):
            choose(planner)
    assert calls == [NVIDIA_PLANNER] * 2


@pytest.mark.parametrize("changes", [{"model": "wrong"}, {"usage": {}}, {"choices": []}])
def test_wrong_identity_or_usage_cannot_fall_back(tmp_path, changes):
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: reply(r, VALID, **changes))
    ) as client:
        planner = Planner(client, settings(), Ledger(tmp_path / "db"))
        with pytest.raises(AgentLimitError, match="Invalid NVIDIA"):
            choose(planner)


def test_deployment_quota_requires_provision_and_active_lease(tmp_path):
    old = DeploymentLedger(provision(tmp_path / "old", Decimal(1)))
    with pytest.raises(AgentLimitError):
        old.admit(10, nvidia=True)
    instance = provision(tmp_path / "live", Decimal(1), nvidia_calls=3)
    ledger = DeploymentLedger(instance)
    run = ledger.admit(60, nvidia=True)
    with pytest.raises(sqlite3.IntegrityError):
        ledger.reserve_nvidia("other", NVIDIA_PLANNER, 100, 10)

    def reserve(_):
        try:
            DeploymentLedger(instance).reserve_nvidia(run, NVIDIA_PLANNER, 100, 10)
            return 1
        except AgentLimitError:
            return 0

    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(reserve, range(10))) == 3
    assert DeploymentLedger(instance).nvidia_count(run) == 3
    with pytest.raises(AgentLimitError):
        ledger.admit(60, nvidia=True)
    ledger.release(run)
    assert ledger.admit(60)


def test_missing_key_and_zero_quota_never_send(tmp_path):
    ledger = Ledger(tmp_path / "db")
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("network"))) as client:
        for change in ({"nvidia_api_key": None}, {"nvidia_call_limit": 0}):
            with pytest.raises(AgentLimitError):
                choose(Planner(client, settings().model_copy(update=change), ledger))
    assert ledger.nvidia_count("run") == 0


def test_verifier_cannot_approve_with_partial_or_invented_claims(tmp_path):
    from time import monotonic

    from payday.agent.verification import review_report

    r = recorded("held-one-usdc")

    def send(request):
        assert json.loads(request.content)["model"] == NVIDIA_VERIFIER
        return reply(request, '{"header":"supported","invented":"supported"}')

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        planner = Planner(client, settings(), Ledger(tmp_path / "db"))
        with pytest.raises(AgentLimitError, match="Invalid NVIDIA"):
            review_report(
                r.report,
                r.verification_evidence,
                r.report,
                planner,
                "run",
                Decimal(1),
                monotonic() + 10,
                0,
            )


def test_recorded_openai_verification_cannot_be_relabelled():
    data = recorded("held-one-usdc").model_dump(mode="json")
    data["provider"] = "nvidia"
    with pytest.raises(ValidationError):
        InvestigationResult.model_validate(data)


def test_nvidia_only_cannot_spend_openai_allowance(tmp_path):
    instance = provision(tmp_path / "service", Decimal(0), nvidia_calls=2)
    ledger = DeploymentLedger(instance)
    with pytest.raises(AgentLimitError):
        ledger.admit(30)
    run = ledger.admit(30, nvidia=True)
    ledger.reserve_nvidia(run, NVIDIA_PLANNER, 0, 2)
    with ledger.connect() as db:
        db.execute("DROP TABLE nvidia_calls")
    with pytest.raises(AgentLimitError):
        ledger.reserve_nvidia(run, NVIDIA_PLANNER, 0, 2)

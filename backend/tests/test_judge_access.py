from secrets import token_urlsafe

import pytest
from fastapi.testclient import TestClient

from payday.agent.deployment import AdmissionLimitError, Deployment, DeploymentLedger
from payday.main import app


def test_provider_boundary_and_free_archive(deployment_auth, monkeypatch):
    judge = token_urlsafe(40)
    monkeypatch.setenv("PAYDAY_JUDGE_INVITATION", judge)
    path = "/api/evidence/live/markets/unsupported"
    with TestClient(app, base_url="https://testserver") as http:
        assert http.get("/api/investigations/recorded").status_code == 200
        assert http.get(path).status_code == 401
        assert http.get(path, headers={"X-Payday-Invitation": "invalid"}).status_code == 401
        assert http.get(path, headers={"X-Payday-Invitation": judge}).status_code == 422
        assert http.post("/api/investigations/stream", json={"case_id": "test"}).status_code == 401
        assert (
            http.post(
                "/api/investigations/stream",
                json={"case_id": "test", "max_cost_usd": "1"},
                headers={"X-Payday-Invitation": judge},
            ).status_code
            == 422
        )
    with TestClient(app) as http:
        assert http.get(path, headers={"X-Payday-Invitation": judge}).status_code == 401


def test_provider_admissions_shared_across_instances(deployment_auth):
    config = Deployment.authorized(deployment_auth["Authorization"])
    ledger = DeploymentLedger(config)
    leases = [ledger.admit_read() for _ in range(4)]
    with pytest.raises(AdmissionLimitError):
        DeploymentLedger(config).admit_read()
    for key in leases:
        ledger.release_read(key)
    for _ in range(26):
        ledger.release_read(ledger.admit_read())
    with pytest.raises(AdmissionLimitError):
        DeploymentLedger(config).admit_read()
    # Provider traffic has its own quota and consumes no paid admissions.
    ledger.release(ledger.admit(30))

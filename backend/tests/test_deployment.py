import sqlite3
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from payday.agent.budget import AgentLimitError, Ledger, Usage
from payday.agent.deployment import AdmissionLimitError, Deployment, DeploymentLedger, provision
from payday.main import app


def test_offline_library_and_explicit_admission(deployment_auth, monkeypatch):
    with TestClient(app) as client:
        ids = client.get("/api/investigations/recorded").json()
        row = client.get("/api/investigations/recorded/" + ids[0]).json()
        assert row["verification_status"] == "verified"
        assert client.get("/api/investigations/recorded/missing").status_code == 404
        for endpoint in ("/api/investigations", "/api/investigations/stream"):
            assert client.post(endpoint, json={"case_id": "x"}).status_code == 401
            assert (
                client.post(
                    endpoint, json={"case_id": "x", "max_cost_usd": "1"}, headers=deployment_auth
                ).status_code
                == 422
            )
            assert (
                client.post(
                    endpoint, json={"case_id": "x" * 16400}, headers=deployment_auth
                ).status_code
                == 413
            )
        monkeypatch.delenv("PAYDAY_DEPLOYMENT_ID")
        assert (
            client.post(
                "/api/investigations", json={"case_id": "x"}, headers=deployment_auth
            ).status_code
            == 503
        )
        assert client.get("/api/investigations/recorded/" + ids[0]).status_code == 200


def test_deployment_cannot_be_reset_or_seeded_by_development(tmp_path):
    instance = provision(tmp_path / "service", Decimal("0.05"))
    with pytest.raises(FileExistsError):
        provision(instance.path, Decimal(5))
    with pytest.raises(ValueError):
        provision(tmp_path / "excess", Decimal("5.0001"))
    with pytest.raises(AgentLimitError):
        Ledger(instance.path)
    with pytest.raises(AgentLimitError):
        DeploymentLedger(Deployment(instance.path, "e" * 32))
    ledger = DeploymentLedger(instance)
    with pytest.raises(AgentLimitError, match="admission"):
        ledger.reserve("no-lease", "gpt-6.2-sol", b"x", 100, Decimal(1))
    lease = ledger.admit(60)
    key = ledger.reserve(lease, "gpt-6.2-sol", b"x", 100, Decimal(1))
    usage = Usage(
        input_tokens=8,
        cached_tokens=0,
        write_30m=0,
        write_12h=0,
        output_tokens=2,
        reasoning_tokens=0,
    )
    ledger.settle(key, "gpt-6.2-sol", usage, "response")

    def reserve(i):
        try:
            return bool(
                DeploymentLedger(instance).reserve(lease, "gpt-6.2-sol", b"x", 100, Decimal(1))
            )
        except AgentLimitError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert 0 < sum(pool.map(reserve, range(16))) < 16
    paid, held = DeploymentLedger(instance).totals()
    assert paid == usage.charge("gpt-6.2-sol") and 0 < held and paid + held <= 50000000
    instance.path.rename(tmp_path / "unmounted")
    with pytest.raises(sqlite3.OperationalError):
        ledger.reserve("more", "gpt-6.2-sol", b"x", 100, Decimal(1))
    assert not instance.path.exists()


def test_cross_worker_admissions_and_rate_window(tmp_path, monkeypatch):
    from payday.agent import deployment

    now = 1000
    monkeypatch.setattr(deployment, "time", lambda: now)
    config = provision(tmp_path / "deployment", Decimal(5))

    def attempt(i):
        try:
            return DeploymentLedger(config).admit(5)
        except AdmissionLimitError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        accepted = [lease for lease in pool.map(attempt, range(10)) if lease]
    assert len(accepted) == 2
    db = DeploymentLedger(config)
    for key in accepted:
        db.release(key)
    for _ in range(4):
        db.release(db.admit(5))
    with pytest.raises(AdmissionLimitError):
        db.admit(5)
    now += 61
    assert db.admit(5)
    now += 16
    assert db.admit(5)
    assert db.admit(5)


def test_released_development_spend_stays_separate_on_restart(tmp_path, monkeypatch):
    import json

    from payday.agent.budget import CAP, M5_PAID, M6_PAID
    from payday.config import REPO_ROOT

    release = json.loads((REPO_ROOT / "data/hardening/expenditure.json").read_bytes())
    assert len({r["id"] for r in release["calls"]}) == len(release["calls"])
    assert (
        sum(Usage.model_validate(r["usage"]).charge(r["model"]) for r in release["calls"])
        == release["paid_nanousd"]
    )
    assert release["held_nanousd"] == 0
    monkeypatch.setenv("PAYDAY_M5_LEDGER", str(tmp_path / "development"))
    assert (
        Ledger().totals() == Ledger().totals() == (M5_PAID + M6_PAID + release["paid_nanousd"], 0)
    )
    assert Ledger().totals()[0] <= CAP
    service = DeploymentLedger(provision(tmp_path / "isolated", Decimal(5)))
    assert service.totals() == (0, 0) and service.cap == 5_000_000_000
    lease = service.admit(30)
    body = b"x" * 28_000
    service.reserve(lease, "gpt-6.2-astra", body, 512, Decimal(5))
    with pytest.raises(AgentLimitError, match="budget guard"):
        service.reserve(lease, "gpt-6.2-astra", body, 512, Decimal(5))
    service.release(lease)
    with pytest.raises(AgentLimitError, match="admission"):
        service.reserve(lease, "gpt-6.2-sol", b"x", 10, Decimal(5))

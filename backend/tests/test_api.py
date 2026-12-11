from fastapi.testclient import TestClient

from payday.main import app

client = TestClient(app)


def test_health() -> None:
    assert client.get("/api/health").json()["status"] == "ok"


def test_list_and_get_cases() -> None:
    cases = client.get("/api/cases").json()
    assert len(cases) == 4
    one = client.get(f"/api/cases/{cases[0]['id']}")
    assert one.status_code == 200
    # Decimals are serialised as strings so no precision is lost in transit.
    assert isinstance(one.json()["inputs"]["obligations"][0]["amount"], str)


def test_unknown_case_404() -> None:
    assert client.get("/api/cases/nope").status_code == 404


def test_audit_endpoint() -> None:
    r = client.get("/api/cases/jip41-subdao-strategy-2027/audit").json()
    assert len(r["open_obligation_ids"]) == 3
    assert r["issues"]


def test_no_mutating_routes() -> None:
    for route in app.routes:
        if getattr(route, "path", "") in ("/api/investigations", "/api/investigations/stream"):
            assert route.methods == {"POST"}
        else:
            assert getattr(route, "methods", set()) <= {"GET", "HEAD"}

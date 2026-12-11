from fastapi.testclient import TestClient

from payday.main import app

client = TestClient(app)


def legs(plan):
    return [(leg["action"], leg["source"]["asset"]["symbol"]) for leg in plan["legs"]]


def test_recorded_funding_plan_replays_the_committed_capture():
    plan = client.get("/api/records/funding/plan").json()
    assert plan["readiness"] == "ready_with_swap"
    assert plan["executable"] is False
    assert legs(plan) == [("use_existing", "USDC"), ("swap", "JitoSOL")]
    assert plan == client.get("/api/records/funding/plan").json()


def test_policy_what_ifs_change_selection_deterministically():
    capped = client.get("/api/records/funding/plan?max_daily_volume_share=0.00001").json()
    assert capped["policy"]["id"] == "what-if"
    assert legs(capped) == [("use_existing", "USDC"), ("swap", "SOL")]
    split = client.get("/api/records/funding/plan?amount=146").json()
    assert legs(split) == [("use_existing", "USDC"), ("swap", "JitoSOL"), ("swap", "SOL")]
    blocked = client.get("/api/records/funding/plan?max_share_of_holding_sold=0.00001").json()
    assert blocked["readiness"] == "at_risk"


def test_policy_what_if_rejects_out_of_scope_parameters():
    for query in (
        "amount=0",
        "amount=1000.1",
        "max_price_impact=2",
        "unknown=1",
        "amount=1.0000001",
    ):
        assert client.get("/api/records/funding/plan?" + query).status_code == 422


def test_recorded_artifacts_are_whitelisted():
    receipt = client.get("/api/records/artifacts/multiswap").json()
    assert receipt["simulation"]["executed"] is False
    assert client.get("/api/records/artifacts/adversarial").status_code == 200
    assert client.get("/api/records/artifacts/..%2Fpanel").status_code == 404
    assert client.get("/api/records/artifacts/expenditure").status_code == 404
    assert client.get("/api/records/funding/capture").json()["policy"]["id"]


def test_recorded_catalog_includes_revision_and_adaptive_failures():
    ids = client.get("/api/investigations/recorded").json()
    assert any(i.startswith("intentionally-mutated-revision-") for i in ids)
    assert any(i.startswith("rent-") for i in ids)
    assert any(i.startswith("payment-") for i in ids)


def test_recorded_receipt_retains_original_jto_integer_tokens():
    receipt = client.get("/api/records/artifacts/multiswap")
    receipt.raise_for_status()
    effects = receipt.json()["simulation"]["checks"][-1]["effects"]
    (jto,) = (row for row in effects["balances"] if row["asset"] == "JTO")
    assert jto["pre_raw"] == 210150709070881107
    assert jto["post_raw"] == 210150396477286711
    assert str(jto["pre_raw"]).encode() in receipt.content

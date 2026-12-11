"""Regression tests for the public quote, replay and supported-scope boundaries."""

import hashlib
import json
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from payday.agent.graph import run_audit
from payday.cases import load_cases
from payday.contracts import CaseInputs, DexSwapQuote, QuoteRead
from payday.evidence_api import providers
from payday.integrations.assets import ASSETS, SOL, SYSTEM
from payday.integrations.governance import (
    current_proposal,
    executed_transfers,
    inserted_payload,
    reconcile,
)
from payday.integrations.market import historical_market, historical_quote, quote, spot
from payday.integrations.provider import ProviderError, Providers
from payday.integrations.scope import UnsupportedAssetError, UnsupportedGovernanceProgramError
from payday.integrations.spl_governance import JITO_GOVERNANCE_PROGRAM
from payday.integrations.tiprouter import CASE_ID, TREASURY
from payday.main import app
from tests.test_ingestion import CUTOFF, DIR, P20, PAY20, recorded, settings

LIVE_REQUEST = {"input_symbol": "SOL", "output_symbol": "USDC", "raw": 10**9, "slippage_bps": 50}


def test_jip8_api_exposes_uncertainty_without_quote_values_or_execution():
    client = TestClient(app)
    inputs = client.get(f"/api/cases/{CASE_ID}/inputs").json()
    (unavailable,) = inputs["historical_quotes"]
    assert unavailable["status"] == "unavailable"
    assert unavailable["reason"] == "no_historical_quote_source"
    assert unavailable["as_of"] == inputs["as_of"]
    assert unavailable["input"]["asset"]["symbol"] == "JitoSOL"
    assert unavailable["output_asset"]["symbol"] == "SOL"
    assert inputs["staking_redemptions"] == []
    assert "ground_truth" not in inputs and "quote" not in unavailable
    result = client.get(f"/api/cases/{CASE_ID}/audit").json()
    assert result["readiness"] == "undetermined"
    assert run_audit(load_cases()[CASE_ID].inputs)["readiness"] == "undetermined"
    assert {issue["code"] for issue in result["issues"]} >= {
        "historical_quote_unavailable",
        "redemption_terms_unavailable",
    }


def test_historical_quote_lookup_never_instantiates_live_provider(deployment_auth):
    client = TestClient(app, headers=deployment_auth)
    params = LIVE_REQUEST | {"as_of": CUTOFF.isoformat()}
    assert client.get("/api/evidence/live/quote", params=params).status_code == 422

    def unexpected_provider():
        pytest.fail("Historical quote lookup invoked a live provider")

    app.dependency_overrides[providers] = unexpected_provider
    try:
        response = client.get("/api/evidence/archive/quote", params=params)
        assert response.status_code == 200
        assert response.json() == historical_quote(
            SOL, ASSETS["USDC"], 10**9, CUTOFF, 50
        ).model_dump(mode="json")
    finally:
        app.dependency_overrides.pop(providers)


def test_case_rejects_unavailability_claim_at_different_cutoff():
    inputs = load_cases()[CASE_ID].inputs.model_dump()
    inputs["historical_quotes"][0]["as_of"] = CUTOFF + timedelta(seconds=1)
    with pytest.raises(ValidationError, match="cutoff must match"):
        CaseInputs.model_validate(inputs)


def test_jip8_inputs_cannot_use_live_liquidity_evidence_even_if_redated():
    inputs = load_cases()[CASE_ID].inputs.model_dump()
    inputs["evidence"][0].update(source_type="liquidity_api", use="archive")
    with pytest.raises(ValidationError, match="cannot be supplemented"):
        CaseInputs.model_validate(inputs)


def test_quote_capture_preserves_exact_body_and_can_be_revalidated():
    row = json.loads((DIR / "quote.json").read_text())[0]
    result = quote(recorded("quote"), SOL, ASSETS["USDC"], 10**9, 50)
    q, capture = result.quote, result.capture
    assert isinstance(q, DexSwapQuote)
    assert q.settlement == "atomic_on_success"
    assert (q.expected_rate, q.minimum_rate) == (Decimal("57.305685"), Decimal("57.019157"))
    assert q.route[0].swap.label == "BisonFi" and q.route[0].percent == 100
    assert q.route[0].swap.fee_raw is None and q.platform_fee is None
    assert capture.request.url == "https://" + row["host"] + row["request"]
    assert capture.response_json == row["response"]
    assert (
        capture.request_sha256 == hashlib.sha256(f"GET {capture.request.url}".encode()).hexdigest()
    )
    assert capture.response_sha256 == hashlib.sha256(row["response"].encode()).hexdigest()
    assert result.evidence.content_sha256 == capture.response_sha256
    assert q.observed_at == result.evidence.observed_at
    assert capture.received_at == result.evidence.retrieved_at <= result.checked_at
    assert QuoteRead.model_validate_json(result.model_dump_json()) == result


def test_route_fee_fields_and_provider_extensions_are_retained():
    def mutate(key, row):
        if isinstance(key, str):
            mint = row["outputMint"]
            row["routePlan"][0]["swapInfo"].update(feeAmount="1285", feeMint=mint)
            row["platformFee"] = {"amount": "10", "feeBps": 1}
            row["additionalProviderDetails"] = {"futureField": "kept"}

    result = quote(recorded("quote", mutate), SOL, ASSETS["USDC"], 10**9, 50)
    route_fee = result.quote.route[0].swap
    assert (route_fee.fee_raw, route_fee.fee_mint) == (1285, ASSETS["USDC"].mint)
    assert result.quote.platform_fee.amount_raw == 10
    assert (
        json.loads(result.capture.response_json)["additionalProviderDetails"]["futureField"]
        == "kept"
    )


@pytest.mark.parametrize("area", ["request", "body", "typed_route", "evidence"])
def test_quote_integrity_detects_divergent_capture_or_projection(area):
    result = quote(recorded("quote"), SOL, ASSETS["USDC"], 10**9, 50)
    data = result.model_dump(mode="json")
    capture = data["capture"]
    if area == "request":
        capture["request"]["slippage_bps"] = 51
    elif area == "body":
        capture["response_json"] += " "
    elif area == "typed_route":
        data["quote"]["route"][0]["swap"]["label"] = "Changed AMM"
    else:
        data["evidence"]["content_sha256"] = "0" * 64
    with pytest.raises(ValidationError, match="mismatch|does not match"):
        QuoteRead.model_validate(data)


def test_scope_validation_happens_before_market_and_governance_requests():
    def no_read(_request):
        pytest.fail("Unsupported scope reached provider transport")

    api = Providers(httpx.Client(transport=httpx.MockTransport(no_read)), settings())
    wrong_asset = ASSETS["USDC"].model_copy(update={"decimals": 9})
    for read in (
        lambda: spot(api, wrong_asset),
        lambda: historical_market(api, wrong_asset, CUTOFF),
        lambda: historical_quote(SOL, wrong_asset, 10**9, CUTOFF),
        lambda: quote(api, wrong_asset, SOL, 10**9, 50),
    ):
        with pytest.raises(UnsupportedAssetError):
            read()
    for read in (
        lambda: current_proposal(api, P20, program=SYSTEM),
        lambda: inserted_payload(api, P20, PAY20, 359739383, program=SYSTEM),
        lambda: reconcile(api, 1527, 2, P20, PAY20, 359739383, program=SYSTEM),
        lambda: executed_transfers(api, P20, TREASURY, 359739383, program=SYSTEM),
    ):
        with pytest.raises(UnsupportedGovernanceProgramError):
            read()


def test_typed_scope_errors_over_http(deployment_auth):
    client = TestClient(app, headers=deployment_auth)
    unsupported = client.get("/api/evidence/live/markets/BTC")
    assert unsupported.status_code == 422
    assert unsupported.json()["detail"] == {
        "code": "unsupported_asset",
        "requested": "BTC",
        "supported": list(ASSETS),
    }
    unsupported = client.get(
        f"/api/evidence/archive/proposals/{P20}/payloads/{PAY20}",
        params={"program": SYSTEM, "slot": 359739383},
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["detail"] == {
        "code": "unsupported_governance_program",
        "requested": SYSTEM,
        "supported": [JITO_GOVERNANCE_PROGRAM],
    }


def test_live_governance_rejects_account_owned_by_another_program():
    def mutate(key, row):
        if key["method"] == "getAccountInfo":
            row["result"]["value"]["owner"] = SYSTEM

    with pytest.raises(UnsupportedGovernanceProgramError) as error:
        current_proposal(recorded("current_proposal", mutate), P20)
    assert error.value.detail.requested == SYSTEM


def test_quote_capture_refuses_credentialed_endpoint_before_network():
    def no_read(_request):
        pytest.fail("Invalid provider endpoint reached transport")

    config = settings().model_copy(update={"jupiter_base_url": "https://user:opaque@example.test"})
    api = Providers(httpx.Client(transport=httpx.MockTransport(no_read)), config)
    with pytest.raises(ProviderError) as error:
        quote(api, SOL, ASSETS["USDC"], 10**9, 50)
    assert "opaque" not in str(error.value)

"""Opt-in live checks: ``PAYDAY_LIVE_TESTS=1 uv run pytest -m live``. Read-only."""

import os

import pytest

from payday.config import get_settings
from payday.integrations.http import make_client

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("PAYDAY_LIVE_TESTS") != "1", reason="live tests are opt-in"),
]


def test_helius_rpc_health() -> None:
    with make_client() as c:
        r = c.post(
            get_settings().helius_rpc_url(), json={"jsonrpc": "2.0", "id": 1, "method": "getHealth"}
        )
    assert r.json()["result"] == "ok"


def test_coingecko_pro_ping() -> None:
    s = get_settings()
    assert s.coingecko_api_key
    with make_client() as c:
        r = c.get(
            f"{s.coingecko_base_url}/ping",
            headers={"x-cg-pro-api-key": s.coingecko_api_key.get_secret_value()},
        )
    assert r.status_code == 200


def test_jupiter_quote() -> None:
    with make_client() as c:
        r = c.get(
            f"{get_settings().jupiter_base_url}/swap/v1/quote",
            params={
                "inputMint": "So11111111111111111111111111111111111111112",
                "outputMint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                "amount": "1000000000",
                "slippageBps": 50,
            },
        )
    assert int(r.json()["outAmount"]) > 0


def test_selected_models_available() -> None:
    s = get_settings()
    if s.llm_provider == "nvidia":
        from payday.agent.contracts import NVIDIA_PLANNER, NVIDIA_VERIFIER
        from payday.agent.nvidia import ENDPOINT

        assert s.nvidia_api_key
        with make_client() as c:
            catalog = c.get(
                ENDPOINT + "/models",
                headers={"Authorization": "Bearer " + s.nvidia_api_key.get_secret_value()},
            )
            assert catalog.status_code == 200
            assert {NVIDIA_PLANNER, NVIDIA_VERIFIER} <= {m["id"] for m in catalog.json()["data"]}
        return
    assert s.openai_api_key and s.openai_model and s.openai_verifier_model
    with make_client() as c:
        for m in (s.openai_model, s.openai_verifier_model):
            r = c.get(
                f"{s.openai_base_url}/models/{m}",
                headers={"Authorization": f"Bearer {s.openai_api_key.get_secret_value()}"},
            )
            assert r.status_code == 200

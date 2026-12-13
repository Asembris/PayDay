"""Live, read-only verification of every external capability Payday depends on.

Run: ``uv run python scripts/verify_apis.py``. Writes a redacted report to
``docs/evidence/api-verification.json``. No transactions are signed or sent.
"""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from typing import Any

from payday.agent.contracts import NVIDIA_PLANNER, NVIDIA_VERIFIER
from payday.agent.nvidia import ENDPOINT
from payday.config import REPO_ROOT, get_settings
from payday.integrations.http import make_client

JTO_MINT = "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL"
JITOSOL_MINT = "J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOL_MINT = "So11111111111111111111111111111111111111112"
JITO_TREASURY = "5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF"

SECRET_PATTERNS = [
    re.compile(r"nvapi-[A-Za-z0-9_-]+"),
    re.compile(r"api-key=[^&\s\"]+"),
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
]


def redact(text: str) -> str:
    for p in SECRET_PATTERNS:
        text = p.sub("<redacted>", text)
    return text


def check(name: str, fn: Any) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        detail = fn()
        ok = True
    except Exception as exc:  # noqa: BLE001 - report every failure verbatim (redacted)
        detail = {"error": redact(f"{type(exc).__name__}: {exc}")}
        ok = False
    return {
        "check": name,
        "ok": ok,
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "detail": detail,
    }


def main() -> None:
    s = get_settings()
    client = make_client(timeout=45)
    results: list[dict[str, Any]] = []

    # ---------------- OpenAI ----------------
    oa_headers = {
        "Authorization": f"Bearer {s.openai_api_key.get_secret_value() if s.openai_api_key else ''}"
    }

    def openai_model(model: str | None) -> Any:
        def run() -> dict[str, Any]:
            assert model, "model not configured"
            r = client.get(f"{s.openai_base_url}/models/{model}", headers=oa_headers)
            r.raise_for_status()
            g = client.post(
                f"{s.openai_base_url}/responses",
                headers=oa_headers,
                json={
                    "model": model,
                    "input": "Reply with the single word OK.",
                    "max_output_tokens": 256,
                },
            )
            g.raise_for_status()
            body = g.json()
            text = "".join(
                c.get("text", "")
                for item in body.get("output", [])
                for c in item.get("content", []) or []
            )
            return {
                "model": model,
                "listed": r.json().get("id"),
                "responses_api": g.status_code,
                "status": body.get("status"),
                "output_text": text.strip()[:40],
                "usage": body.get("usage", {}).get("total_tokens"),
            }

        return run

    def openai_structured(model: str | None) -> Any:
        def run() -> dict[str, Any]:
            assert model, "model not configured"
            schema = {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            }
            g = client.post(
                f"{s.openai_base_url}/responses",
                headers=oa_headers,
                json={
                    "model": model,
                    "input": "Return ok=true.",
                    "max_output_tokens": 256,
                    "text": {
                        "format": {
                            "type": "json_schema",
                            "name": "probe",
                            "schema": schema,
                            "strict": True,
                        }
                    },
                },
            )
            g.raise_for_status()
            body = g.json()
            text = "".join(
                c.get("text", "")
                for item in body.get("output", [])
                for c in item.get("content", []) or []
            )
            return {"model": model, "structured_output": json.loads(text)}

        return run

    if s.llm_provider == "nvidia":

        def nvidia_catalog() -> dict[str, bool]:
            if not s.nvidia_api_key:
                raise ValueError("NVIDIA credentials unavailable")
            response = client.get(
                ENDPOINT + "/models",
                headers={"Authorization": "Bearer " + s.nvidia_api_key.get_secret_value()},
            )
            response.raise_for_status()
            listed = {entry["id"] for entry in response.json()["data"]}
            if not {NVIDIA_PLANNER, NVIDIA_VERIFIER} <= listed:
                raise ValueError("Selected NVIDIA model missing")
            return {NVIDIA_PLANNER: True, NVIDIA_VERIFIER: True}

        results.append(check("nvidia.catalog", nvidia_catalog))
    else:
        results.append(check("openai.primary_model", openai_model(s.openai_model)))
        results.append(check("openai.verifier_model", openai_model(s.openai_verifier_model)))
        results.append(check("openai.primary_structured_output", openai_structured(s.openai_model)))

    # ---------------- CoinGecko Pro ----------------
    cg_headers = {
        "x-cg-pro-api-key": s.coingecko_api_key.get_secret_value() if s.coingecko_api_key else ""
    }

    def cg(path: str, params: dict[str, Any] | None = None) -> Any:
        r = client.get(f"{s.coingecko_base_url}{path}", headers=cg_headers, params=params)
        r.raise_for_status()
        return r.json()

    def cg_key() -> dict[str, Any]:
        k = cg("/key")
        return {
            k_: k.get(k_) for k_ in ("plan", "rate_limit_request_per_minute", "monthly_call_credit")
        }

    def cg_simple() -> Any:
        return cg(
            "/simple/price",
            {
                "ids": "jito-governance-token,solana,jito-staked-sol,usd-coin",
                "vs_currencies": "usd",
                "include_last_updated_at": "true",
            },
        )

    def cg_onchain() -> dict[str, Any]:
        d = cg(f"/onchain/simple/networks/solana/token_price/{JTO_MINT},{JITOSOL_MINT}")
        return d["data"]["attributes"]["token_prices"]

    def cg_history() -> dict[str, Any]:
        d = cg(
            "/coins/jito-governance-token/history", {"date": "20-08-2024", "localization": "false"}
        )
        return {"date": "2024-08-20", "jto_usd": d["market_data"]["current_price"]["usd"]}

    def cg_range() -> dict[str, Any]:
        # 7-day window before JIP-5 execution: supports the TWAP rule in the bounty terms.
        d = cg(
            "/coins/jito-governance-token/market_chart/range",
            {"vs_currency": "usd", "from": 1723532247, "to": 1724137047},
        )
        return {"points": len(d["prices"]), "first": d["prices"][0], "last": d["prices"][-1]}

    results.append(check("coingecko.key_plan", cg_key))
    results.append(check("coingecko.simple_price", cg_simple))
    results.append(check("coingecko.onchain_token_price", cg_onchain))
    results.append(check("coingecko.historical_snapshot", cg_history))
    results.append(check("coingecko.market_chart_range", cg_range))

    # ---------------- Helius ----------------
    def rpc(method: str, params: list[Any]) -> Any:
        r = client.post(
            s.helius_rpc_url(),
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )
        r.raise_for_status()
        body = r.json()
        if "error" in body:
            raise RuntimeError(body["error"])
        return body["result"]

    def helius_basic() -> dict[str, Any]:
        return {
            "health": rpc("getHealth", []),
            "slot": rpc("getSlot", []),
            "jito_treasury_sol": rpc("getBalance", [JITO_TREASURY])["value"] / 1e9,
        }

    def helius_tokens() -> dict[str, Any]:
        r = rpc(
            "getTokenAccountsByOwner",
            [JITO_TREASURY, {"mint": JTO_MINT}, {"encoding": "jsonParsed"}],
        )
        return {
            "jto_accounts": [
                a["account"]["data"]["parsed"]["info"]["tokenAmount"]["uiAmountString"]
                for a in r["value"]
            ]
        }

    def helius_das() -> dict[str, Any]:
        a = rpc("getAsset", [JITOSOL_MINT])
        return {"id": a["id"], "symbol": a.get("content", {}).get("metadata", {}).get("symbol")}

    def helius_enhanced() -> dict[str, Any]:
        key = s.helius_api_key.get_secret_value() if s.helius_api_key else ""
        r = client.get(
            f"https://api.helius.xyz/v0/addresses/{JITO_TREASURY}/transactions",
            params={"api-key": key, "limit": 1},
        )
        r.raise_for_status()
        tx = r.json()[0]
        return {"latest_type": tx.get("type"), "timestamp": tx.get("timestamp")}

    results.append(check("helius.rpc_basic", helius_basic))
    results.append(check("helius.token_accounts", helius_tokens))
    results.append(check("helius.das_get_asset", helius_das))
    results.append(check("helius.enhanced_transactions", helius_enhanced))

    # ---------------- Jupiter (no key) ----------------
    def jup_quote() -> dict[str, Any]:
        r = client.get(
            f"{s.jupiter_base_url}/swap/v1/quote",
            params={
                "inputMint": JTO_MINT,
                "outputMint": USDC_MINT,
                "amount": str(100_000 * 10**9),
                "slippageBps": 50,
            },
        )
        r.raise_for_status()
        q = r.json()
        return {
            "in_jto": 100_000,
            "out_usdc": int(q["outAmount"]) / 1e6,
            "price_impact_pct": q.get("priceImpactPct"),
            "route_hops": len(q.get("routePlan", [])),
            "context_slot": q.get("contextSlot"),
        }

    def jup_price() -> Any:
        r = client.get(
            f"{s.jupiter_base_url}/price/v3",
            params={"ids": f"{JTO_MINT},{JITOSOL_MINT},{SOL_MINT}"},
        )
        r.raise_for_status()
        return {k: v.get("usdPrice") for k, v in r.json().items()}

    def jup_pro_host() -> dict[str, Any]:
        r = client.get(
            "https://api.jup.ag/swap/v1/quote",
            params={"inputMint": SOL_MINT, "outputMint": USDC_MINT, "amount": "1000000000"},
        )
        return {"status": r.status_code, "note": "api.jup.ag without x-api-key"}

    results.append(check("jupiter.lite_quote", jup_quote))
    results.append(check("jupiter.lite_price_v3", jup_price))
    results.append(check("jupiter.api_host_without_key", jup_pro_host))

    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "read_only": True,
        "results": results,
    }
    out = REPO_ROOT / "docs" / "evidence" / "api-verification.json"
    if s.llm_provider == "nvidia":
        out = REPO_ROOT / ".payday" / "nvidia-api-verification.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = redact(json.dumps(report, indent=2, default=str))
    out.write_text(text + "\n", encoding="utf-8")
    for r_ in results:
        print(
            ("PASS" if r_["ok"] else "FAIL").ljust(5),
            r_["check"].ljust(36),
            redact(json.dumps(r_["detail"], default=str))[:160],
        )


if __name__ == "__main__":
    main()

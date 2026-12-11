"""Read-only provider transport. Provider errors never include credentialed URLs or bodies."""

from __future__ import annotations

import base64
import hashlib
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any, Literal

import httpx
from solders.transaction import VersionedTransaction

from payday.config import Settings
from payday.contracts import Evidence, SourceType
from payday.contracts.jupiter import JupiterQuoteRequest, QuoteRead


class ProviderError(RuntimeError):
    pass


def evidence(
    kind: SourceType,
    locator: str,
    description: str,
    observed: datetime,
    slot: int | None = None,
    *,
    use: Literal["live", "archive", "evaluation"] = "live",
    content_sha256: str | None = None,
    retrieved_at: datetime | None = None,
) -> Evidence:
    identity = f"{kind}:{locator}:{observed.isoformat()}:{slot}:{description}"
    if content_sha256 is not None:
        identity += f":{content_sha256}"
    return Evidence(
        id=f"{kind.value}.{hashlib.sha256(identity.encode()).hexdigest()[:24]}",
        source_type=kind,
        use=use,
        locator=locator,
        description=description,
        slot=slot,
        observed_at=observed,
        retrieved_at=retrieved_at or datetime.now(UTC),
        content_sha256=content_sha256,
    )


def retry_delay(header: str | None, attempt: int) -> float:
    if header is None:
        return float(0.25 * 2**attempt)
    try:
        delay = (
            float(header)
            if header.isdigit()
            else (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()
        )
    except (TypeError, ValueError, OverflowError):
        return float(0.25 * 2**attempt)
    if delay > 5:
        raise ProviderError("Provider requested a longer cooldown")
    return max(0.0, delay)


class Providers:
    def __init__(
        self, client: httpx.Client, settings: Settings, sleep: Callable[[float], None] = time.sleep
    ):
        self.client = client
        self.settings = settings
        self.sleep = sleep

    def _read(self, method: str, url: str, **kwargs: Any) -> tuple[Any, httpx.Response]:
        for attempt in range(3):
            delay = None
            try:
                response = self.client.request(method, url, **kwargs)
            except httpx.TransportError:
                pass
            else:
                if response.status_code == 200:
                    try:
                        data = json.loads(response.content, parse_float=Decimal)
                    except ValueError:
                        raise ProviderError("Invalid upstream JSON") from None
                    if method == "GET" or not isinstance(data, dict) or not data.get("error"):
                        return data, response
                    code = data["error"].get("code")
                    if code not in (-32429, 429, -32005, -32016, -32004):
                        raise ProviderError(
                            f"RPC rejected read (code {code if type(code) is int else 'unknown'})"
                        )
                elif response.status_code not in (408, 429, 500, 502, 503, 504):
                    raise ProviderError(f"Provider returned HTTP {response.status_code}")
                delay = response.headers.get("Retry-After")
            if attempt < 2:
                self.sleep(retry_delay(delay, attempt))
        raise ProviderError("Provider temporarily unavailable after three attempts")

    def rpc(self, method: str, params: list[Any]) -> Any:
        if method == "simulateTransaction":
            raise ValueError("Use the fixed unsigned simulation options")
        return self._rpc_read(method, params)

    def _rpc_read(self, method: str, params: list[Any]) -> Any:
        if method not in {
            "getBalance",
            "getTokenAccountsByOwner",
            "getBlockTime",
            "getTransactionsForAddress",
            "getTransaction",
            "getAccountInfo",
            "getProgramAccounts",
            "getMultipleAccounts",
            "getLatestBlockhash",
            "getMinimumBalanceForRentExemption",
            "simulateTransaction",
        }:
            raise ValueError("Unsupported RPC read")
        if not self.settings.helius_api_key:
            raise ProviderError("Helius is not configured")
        data, _ = self._read(
            "POST",
            "https://mainnet.helius-rpc.com/",
            headers={"x-api-key": self.settings.helius_api_key.get_secret_value()},
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )
        if not isinstance(data, dict) or "result" not in data:
            raise ProviderError("Missing RPC result")
        return data["result"]

    def simulate_unsigned(
        self, wire_base64: str, min_slot: int, accounts: list[str]
    ) -> tuple[list[Any], Any]:
        wire = base64.b64decode(wire_base64, validate=True)
        if len(wire) > 1232 or not wire.startswith(bytes([1]) + bytes(64) + bytes([128, 1])):
            raise ValueError("Expected an unsigned single-authority v0 transaction")
        VersionedTransaction.from_bytes(wire).sanitize()
        params = [
            wire_base64,
            {
                "encoding": "base64",
                "commitment": "confirmed",
                "minContextSlot": min_slot,
                "sigVerify": False,
                "replaceRecentBlockhash": True,
                "innerInstructions": True,
                "accounts": {"encoding": "base64", "addresses": accounts},
            },
        ]
        return params, self._rpc_read("simulateTransaction", params)

    def swap_instructions(self, read: QuoteRead, owner: str) -> tuple[str, str]:
        endpoint = self.settings.jupiter_base_url.rstrip("/") + "/swap/v1/swap-instructions"
        if (
            endpoint
            not in {
                "https://lite-api.jup.ag/swap/v1/swap-instructions",
                "https://api.jup.ag/swap/v1/swap-instructions",
            }
            or endpoint
            != read.capture.request.endpoint.removesuffix("/quote") + "/swap-instructions"
        ):
            raise ProviderError("Builder and captured quote require the same Jupiter origin")
        options = json.dumps(
            {
                "userPublicKey": owner,
                "wrapAndUnwrapSol": False,
                "prioritizationFeeLamports": 0,
                "dynamicComputeUnitLimit": False,
            }
        )
        body = options[:-1] + ',"quoteResponse":' + read.capture.response_json + "}"
        _, response = self._read(
            "POST", endpoint, content=body.encode(), headers={"Content-Type": "application/json"}
        )
        return body, response.content.decode("utf-8")

    def coingecko(self, path: str, **params: str) -> Any:
        key = self.settings.coingecko_api_key
        if not key:
            raise ProviderError("CoinGecko is not configured")
        data, _ = self._read(
            "GET",
            self.settings.coingecko_base_url + path,
            headers={"x-cg-pro-api-key": key.get_secret_value()},
            params=params,
        )
        return data

    def jupiter(self, path: str, **params: str) -> Any:
        data, _ = self._read("GET", self.settings.jupiter_base_url + path, params=params)
        return data

    def jupiter_quote(self, request: JupiterQuoteRequest) -> tuple[str, datetime]:
        _, response = self._read("GET", request.url)
        received_at = datetime.now(UTC)
        try:
            return response.content.decode("utf-8"), received_at
        except UnicodeDecodeError:
            raise ProviderError("Jupiter quote response is not UTF-8 JSON") from None

    def forum(self, path: str) -> Any:
        data, _ = self._read("GET", "https://forum.jito.network" + path)
        return data

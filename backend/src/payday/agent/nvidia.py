"""Strict chat completions on the pinned NVIDIA integration endpoint."""

import json
import sqlite3
from time import monotonic, sleep
from typing import Any

import httpx

from payday.agent.budget import AgentLimitError, Ledger, Usage
from payday.agent.contracts import Call
from payday.config import Settings

ENDPOINT = "https://integrate.api.nvidia.com/v1"


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def validate_output(text: str, schema: dict[str, Any]) -> None:
    """Validate the two closed schema shapes emitted by the planner and verifier."""
    data = json.loads(text, object_pairs_hook=unique_object)
    if not isinstance(data, dict) or set(data) != set(schema["required"]):
        raise ValueError
    for name, value in data.items():
        field = schema["properties"][name]
        if field["type"] == "array":
            if not isinstance(value, list) or len(value) > field["maxItems"]:
                raise ValueError
            if any(item not in field["items"].get("enum", []) for item in value):
                raise ValueError
        elif field["type"] != "string" or value not in field["enum"]:
            raise ValueError


def complete(
    client: httpx.Client,
    settings: Settings,
    ledger: Ledger,
    run: str,
    model: str,
    instructions: str,
    context: str,
    schema: dict[str, Any],
    remaining: float,
) -> tuple[str, Call]:
    if not settings.nvidia_api_key or settings.llm_provider != "nvidia":
        raise AgentLimitError("NVIDIA credentials or provider configuration missing")
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": context},
            ],
            "temperature": 0,
            "max_tokens": 512,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "structured_result", "strict": True, "schema": schema},
            },
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    if len(body) > 32000:
        raise AgentLimitError("NVIDIA request exceeds context envelope")
    start = monotonic()
    for attempt in range(2):
        left = remaining - (monotonic() - start)
        if left <= 0:
            raise AgentLimitError("NVIDIA deadline exhausted")
        try:
            key = ledger.reserve_nvidia(
                run, model, settings.nvidia_call_limit, settings.nvidia_run_limit
            )
            response = client.post(
                ENDPOINT + "/chat/completions",
                content=body,
                headers={
                    "Authorization": "Bearer " + settings.nvidia_api_key.get_secret_value(),
                    "Content-Type": "application/json",
                },
                timeout=min(left, 40),
                follow_redirects=False,
            )
        except (sqlite3.Error, httpx.HTTPError):
            raise AgentLimitError("NVIDIA persistence or transport failure") from None
        if response.is_success:
            break
        if attempt or response.status_code not in (429, 502, 503, 504):
            raise AgentLimitError(f"NVIDIA HTTP {response.status_code}")
        delay = response.headers.get("Retry-After", "3")
        if (
            not delay.isdecimal()
            or len(delay) > 2
            or int(delay) > min(10, remaining - (monotonic() - start))
        ):
            raise AgentLimitError("NVIDIA cooldown exceeds retry allowance")
        sleep(max(1, int(delay)))

    try:
        raw = json.loads(response.content, object_pairs_hook=unique_object)
        if raw["model"] != model or not isinstance(raw["id"], str) or not raw["id"]:
            raise ValueError
        u = raw["usage"]
        usage = Usage.model_validate(
            {
                "write_30m": 0,
                "write_12h": 0,
                "input_tokens": u["prompt_tokens"],
                "output_tokens": u["completion_tokens"],
                "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                "reasoning_tokens": (u.get("completion_tokens_details") or {}).get(
                    "reasoning_tokens", 0
                ),
            },
            strict=True,
        )
        if (
            usage.input_tokens <= 0
            or not 0 < usage.output_tokens <= 512
            or type(u["total_tokens"]) is not int
            or u["total_tokens"] != usage.input_tokens + usage.output_tokens
            or usage.cached_tokens > usage.input_tokens
            or usage.reasoning_tokens > usage.output_tokens
        ):
            raise ValueError
        ledger.settle_nvidia(key, usage, raw["id"])
        (choice,) = raw["choices"]
        message = choice["message"]
        text = message["content"]
        if (
            choice["finish_reason"] != "stop"
            or message["role"] != "assistant"
            or message.get("refusal")
            or message.get("tool_calls")
            or not isinstance(text, str)
        ):
            raise ValueError
        validate_output(text, schema)
    except (ValueError, TypeError, KeyError, AttributeError, sqlite3.Error):
        raise AgentLimitError("Invalid NVIDIA response, usage or structured output") from None
    return text, Call(
        model=model,
        response_id=raw["id"],
        latency_ms=int((monotonic() - start) * 1000),
        usage=usage,
        cost_usd=None,
    )

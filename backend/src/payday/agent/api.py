"""Explicit billable investigation requests and newline-delimited progress events."""

import os
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from payday.agent.budget import AgentLimitError
from payday.agent.contracts import Investigation, InvestigationResult
from payday.agent.deployment import RUN_CAP, AdmissionLimitError, Deployment, DeploymentLedger
from payday.agent.planner import ASTRA, SOL
from payday.agent.runtime import run_events
from payday.config import REPO_ROOT, get_settings

router = APIRouter(prefix="/api/investigations", tags=["investigation"])


class LiveRequestSizeLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"].rstrip("/")
            not in (
                "/api/investigations",
                "/api/investigations/stream",
            )
        ):
            await self.app(scope, receive, send)
            return
        size = 0

        async def bounded_receive() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > 16384:
                raise HTTPException(413, "Live investigation request exceeds 16 KiB")
            return message

        await self.app(scope, bounded_receive, send)


def admit(request: Investigation, authorization: str | None) -> tuple[DeploymentLedger, str]:
    try:
        config = Deployment.authorized(authorization)
        if request.max_cost_usd > RUN_CAP:
            raise HTTPException(422, "Requested live budget exceeds per-run deployment limit")
        ledger = DeploymentLedger(config)
        return ledger, ledger.admit(
            request.timeout_seconds, nvidia=get_settings().llm_provider == "nvidia"
        )
    except PermissionError as exc:
        raise HTTPException(401, str(exc)) from exc
    except AdmissionLimitError as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": "60"}) from exc
    except (sqlite3.Error, AgentLimitError, OSError) as exc:
        raise HTTPException(503, "Deployment persistence unavailable") from exc


@router.get("/availability")
def availability() -> dict[str, bool]:
    """Browser capabilities only. No admission, provider probes or balance disclosures."""
    unavailable = {"reads": False, "investigations": False}
    invitation = os.environ.get("PAYDAY_JUDGE_INVITATION", "")
    token = os.environ.get("PAYDAY_DEPLOYMENT_TOKEN", "")
    if len(invitation) < 32 or len(token) < 32 or token == invitation:
        return unavailable
    settings = get_settings()
    if not settings.helius_api_key:
        return unavailable
    try:
        ledger = DeploymentLedger(Deployment.authorized("Bearer " + token))
    except (sqlite3.Error, AgentLimitError, OSError, ValueError):
        return unavailable
    if settings.llm_provider == "nvidia":
        try:
            with closing(ledger.connect()) as db:
                enabled = bool(settings.nvidia_api_key and ledger.nvidia_allowance(db, 0))
        except (sqlite3.Error, AgentLimitError, OSError, ValueError):
            enabled = False
    else:
        enabled = bool(
            ledger.cap
            and settings.openai_api_key
            and settings.openai_model == SOL
            and settings.openai_verifier_model == ASTRA
            and settings.openai_base_url == "https://api.openai.com/v1"
        )
    return {"reads": True, "investigations": bool(enabled and settings.coingecko_api_key)}


def recordings() -> dict[str, Path]:
    verified = REPO_ROOT / "data/verification"
    hardening = REPO_ROOT / "data/hardening"
    adaptive = REPO_ROOT / "data/investigations"
    archive = {
        p.stem: p
        for folder, patterns in (
            (
                verified,
                ("jip*.json", "direct-*.json", "unseen-*.json", "intentionally-mutated-*.json"),
            ),
            (hardening, ("held-*.json", "pyth-investigation.json")),
            (adaptive, ("payment-*.json", "rent-*.json")),
        )
        for pattern in patterns
        for p in folder.glob(pattern)
    }

    for name in ("payment", "payment-repeat", "rent", "rent-repeat"):
        archive[f"nvidia-{name}"] = REPO_ROOT / "data/nvidia" / f"{name}.json"
    return archive


@router.get("/recorded")
def recorded_catalog() -> list[str]:
    return sorted(recordings())


@router.get("/recorded/{record_id}")
def recorded(record_id: str) -> InvestigationResult:
    name = recordings().get(record_id)
    if name is None:
        raise HTTPException(404, "Unknown recorded investigation")
    return InvestigationResult.model_validate_json(name.read_bytes())


def live_authorization(http: Request, bearer: str | None) -> str | None:
    """Browser invitations are distinct from the operator bearer and never embedded in builds."""
    invitation = http.headers.get("x-payday-invitation")
    if invitation is None:
        return bearer
    expected = os.environ.get("PAYDAY_JUDGE_INVITATION", "")
    token = os.environ.get("PAYDAY_DEPLOYMENT_TOKEN", "")
    local = (
        http.client is not None
        and http.client.host in ("127.0.0.1", "::1")
        and http.url.hostname in ("127.0.0.1", "::1", "localhost")
    )
    if (
        (http.url.scheme != "https" and not local)
        or len(expected) < 32
        or len(token) < 32
        or expected == token
        or not secrets.compare_digest(invitation.encode(), expected.encode())
    ):
        raise HTTPException(401, "Valid judge invitation over HTTPS required")
    return "Bearer " + token


Auth = Annotated[str | None, Header()]


@router.post("")
def investigate_payment(
    request: Investigation, http: Request, authorization: Auth = None
) -> InvestigationResult:
    ledger, key = admit(request, live_authorization(http, authorization))
    try:
        with closing(run_events(request, ledger.instance, key)) as events:
            for item in events:
                if isinstance(item, InvestigationResult):
                    return item
    finally:
        ledger.release(key)
    raise RuntimeError("Investigation worker returned no result")


@router.post(
    "/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "One Event per line followed by the terminal InvestigationResult.",
            "content": {
                "application/x-ndjson": {
                    "schema": {"type": "string"},
                    "x-line-schemas": [
                        {"$ref": "#/components/schemas/Event"},
                        {"$ref": "#/components/schemas/InvestigationResult"},
                    ],
                }
            },
        }
    },
)
def stream_investigation(
    request: Investigation, http: Request, authorization: Auth = None
) -> StreamingResponse:
    ledger, key = admit(request, live_authorization(http, authorization))

    def stream() -> Iterator[str]:
        # Keep the lease until the worker has been closed, including on disconnect.
        try:
            with closing(run_events(request, ledger.instance, key)) as events:
                for item in events:
                    yield item.model_dump_json() + "\n"
        finally:
            ledger.release(key)

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )

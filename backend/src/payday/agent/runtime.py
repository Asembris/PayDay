"""Run each investigation with a killable deadline and a durable shared cost ledger."""

import multiprocessing as mp
from collections.abc import Generator
from decimal import Decimal
from multiprocessing.connection import Connection
from time import monotonic
from uuid import uuid4

import httpx

from payday.agent.budget import NANO, AgentLimitError, Ledger
from payday.agent.contracts import Event, Investigation, InvestigationResult
from payday.agent.deployment import Deployment, DeploymentLedger
from payday.agent.investigation import investigate
from payday.agent.planner import Planner
from payday.agent.tools import Toolkit
from payday.config import REPO_ROOT, get_settings
from payday.integrations.http import make_client
from payday.integrations.provider import Providers


def development_ledger() -> Ledger:
    if get_settings().llm_provider == "nvidia":
        return Ledger(REPO_ROOT / ".payday" / "nvidia-usage.sqlite3")
    return Ledger()


def _worker(
    channel: Connection, req: Investigation, run: str, start: float, deployment: Deployment | None
) -> None:
    try:
        ledger = DeploymentLedger(deployment) if deployment else development_ledger()
        settings = get_settings()
        requests = 0

        def guard(request: httpx.Request) -> None:
            nonlocal requests
            requests += 1
            left = start + req.timeout_seconds - monotonic()
            if requests > 96 or left <= 0:
                raise AgentLimitError("Provider exchange or time budget exhausted")
            for key in ("connect", "pool", "read", "write"):
                current = request.extensions["timeout"].get(key)
                request.extensions["timeout"][key] = min(left, current or left)

        with make_client() as client:
            client.event_hooks["request"].append(guard)
            tools = Toolkit(req, Providers(client, settings))
            planner = Planner(client, settings, ledger)
            result = investigate(
                req, tools, planner, ledger, run, lambda e: channel.send(e), start, reviewer=planner
            )
            channel.send(result)
    except Exception as exc:
        channel.send(
            str(exc)
            if isinstance(exc, AgentLimitError)
            else f"Investigation stopped on {type(exc).__name__}"
        )
    finally:
        channel.close()


def run_events(
    req: Investigation, deployment: Deployment | None = None, lease: str | None = None
) -> Generator[Event | InvestigationResult, None, None]:
    run = lease or uuid4().hex
    start = monotonic()
    if deployment:
        remaining = DeploymentLedger(deployment).time_remaining(run)
        start -= max(0, req.timeout_seconds - remaining)
    ctx = mp.get_context("spawn")
    reader, writer = ctx.Pipe(duplex=False)
    worker = ctx.Process(target=_worker, args=(writer, req, run, start, deployment), daemon=True)
    worker.start()
    writer.close()
    trace = []
    reason = "Investigation exceeded its wall-clock deadline"
    try:
        while (left := start + req.timeout_seconds - monotonic()) > 0 and reader.poll(left):
            try:
                msg = reader.recv()
            except EOFError:
                reason = "Investigation worker exited"
                break
            if isinstance(msg, InvestigationResult):
                yield msg
                return
            if isinstance(msg, Event):
                trace.append(msg)
                yield msg
            else:
                reason = str(msg)
                break
    finally:
        if worker.is_alive():
            worker.terminate()
        worker.join(timeout=2)
        if worker.is_alive():
            worker.kill()
            worker.join()
        reader.close()
    ledger = DeploymentLedger(deployment) if deployment else development_ledger()
    paid, held = ledger.totals(run)
    elapsed = int((monotonic() - start) * 1000)
    terminal = Event(
        run_id=run, seq=len(trace) + 1, elapsed_ms=elapsed, phase="finished", detail=reason
    )
    yield terminal
    yield InvestigationResult(
        run_id=run,
        verification_status="escalated",
        reviews=tuple(e.review for e in trace if e.review),
        request=req,
        status="blocked",
        blockers=(reason,),
        trace=tuple([*trace, terminal]),
        evidence=tuple({e.id: e for step in trace for e in step.evidence}.values()),
        latency_ms=elapsed,
        provider=get_settings().llm_provider,
        nvidia_requests=ledger.nvidia_count(run) if get_settings().llm_provider == "nvidia" else 0,
        openai_cost_usd=Decimal(paid) / NANO,
        outstanding_reservation_usd=Decimal(held) / NANO,
    )

"""A bounded LangGraph action loop with deterministic financial conclusions."""

import json
from collections.abc import Callable
from decimal import Decimal
from time import monotonic
from typing import Protocol, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from payday.agent.budget import NANO, AgentLimitError, Ledger
from payday.agent.contracts import (
    Call,
    Decision,
    Event,
    Exhibit,
    Investigation,
    InvestigationReport,
    InvestigationResult,
    Phase,
    Review,
)
from payday.agent.planner import ASTRA, SOL, Planner
from payday.agent.reporting import material
from payday.agent.tools import Toolkit
from payday.agent.verification import verify
from payday.contracts import Readiness
from payday.integrations.provider import ProviderError
from payday.integrations.scope import UnsupportedScopeError
from payday.transaction_tools import PreparationError


class Selector(Protocol):
    def choose(
        self,
        run: str,
        model: str,
        menu: list[str],
        context: str,
        ids: set[str],
        budget: Decimal,
        remaining: float,
    ) -> tuple[Decision, Call]: ...


class State(TypedDict, total=False):
    decision: Decision
    stopped: bool


def investigate(
    req: Investigation,
    tools: Toolkit,
    planner: Selector,
    ledger: Ledger,
    run_id: str,
    emit: Callable[[Event], None],
    start: float,
    reviewer: Planner | None = None,
) -> InvestigationResult:
    events: list[Event] = []
    blockers: list[str] = []
    steps = 0
    nvidia = isinstance(planner, Planner) and planner.settings.llm_provider == "nvidia"
    astra_used = False
    invalid = 0
    reviews: list[Review] = []
    report: InvestigationReport | None = None
    exhibits: tuple[Exhibit, ...] = ()
    revising = False
    corrected = False
    escalated = False

    def event(
        phase: Phase,
        action: str | None = None,
        decision: Decision | None = None,
        call: Call | None = None,
        detail: str | None = None,
        since: int | None = None,
        review: Review | None = None,
    ) -> None:
        observed = tuple(list(tools.observations.values())[since:]) if since is not None else ()
        e = Event(
            run_id=run_id,
            evidence=tuple(
                tools.refs[i] for i in dict.fromkeys(i for o in observed for i in o.evidence_ids)
            ),
            seq=len(events) + 1,
            elapsed_ms=int((monotonic() - start) * 1000),
            phase=phase,
            review=review,
            action=action,
            decision=decision,
            call=call,
            detail=detail,
            observations=tuple(list(tools.observations.values())[since:])
            if since is not None
            else (),
        )
        events.append(e)
        emit(e)

    def select(state: State) -> State:
        nonlocal steps, astra_used, invalid
        remaining = start + req.timeout_seconds - monotonic()
        if steps >= req.max_steps or remaining <= 0:
            blockers.append("Investigation step or time limit reached")
            return {"stopped": True}
        steps += 1
        previous = state.get("decision")
        difficult = previous is not None and (
            previous.action in ("consult_astra", "diagnose")
            or previous.action.startswith("compare")
        )
        if isinstance(planner, Planner) and nvidia:
            model = planner.planner_model
        else:
            model = ASTRA if difficult and not astra_used else SOL
            astra_used |= model == ASTRA
        menu = tools.menu()
        if (nvidia or astra_used) and "consult_astra" in menu:
            menu.remove("consult_astra")
        if revising:
            menu = sorted(
                (set(menu) - {"finish", "consult_astra"}) | {"rebuild_report", "escalate"}
            )
        target = (
            req.payment.model_dump(mode="json")
            if req.payment
            else req.case_id or req.proposal or req.treasury
        )
        history = [(e.action, e.detail) for e in events if e.phase in ("observed", "blocked")]
        observations = [
            [o.id, o.kind, o.text, o.asset, str(o.value) if o.value is not None else None]
            for o in tools.observations.values()
        ]
        context = json.dumps(
            {
                "target": target,
                "mode": "pinned cutoff; no current data" if tools.case else "live",
                "policy": req.policy.model_dump(mode="json"),
                "available_actions": menu,
                "verification_corrections": [
                    r.model_dump(mode="json") for r in reviews[-1].rejected
                ]
                if revising
                else [],
                "actions_taken": history,
                "observations": observations,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        event("planning", detail=model)
        try:
            d, call = planner.choose(
                run_id, model, menu, context, set(tools.observations), req.max_cost_usd, remaining
            )
        except AgentLimitError as exc:
            blockers.append(str(exc))
            return {"stopped": True}
        event("selected", d.action, d, call)
        if d.action not in menu or not set(d.references) <= set(tools.observations):
            invalid += 1
            event("blocked", d.action, detail="Invalid action or observation IDs")
            if invalid > 1:
                blockers.append("Planner returned invalid actions twice")
            return {
                "decision": Decision(action="invalid_decision", intent="recover", references=()),
                "stopped": bool(blockers),
            }
        return {"decision": d, "stopped": False}

    def act(state: State) -> State:
        nonlocal corrected, escalated
        d = state["decision"]
        if monotonic() >= start + req.timeout_seconds:
            blockers.append("Investigation deadline reached")
            return {"stopped": True}
        if revising and d.action == "rebuild_report":
            corrected = True
            event(
                "observed",
                d.action,
                detail="Rebuild from cutoff-safe source records, rerun funding and reconcile captured receipts",
            )
            return {"stopped": True}
        if d.action in ("finish", "escalate"):
            if d.action == "escalate":
                escalated = revising
                blockers.append(
                    tools.failure
                    or "; ".join(tools.observations[k].text for k in d.references)
                    or "Planner escalated before obtaining a complete verdict"
                )
            return {"stopped": True}
        if d.action == "invalid_decision":
            return {}
        before = len(tools.observations)
        try:
            tools.execute(d)
            event("observed", d.action, since=before)
            if d.action == "simulate" and tools.sim and tools.sim.verified:
                corrected = revising
                return {"stopped": True}
        except (
            PreparationError,
            ProviderError,
            AgentLimitError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            httpx.HTTPError,
        ) as exc:
            reason = (
                str(exc)
                if isinstance(
                    exc, (PreparationError, ProviderError, AgentLimitError, UnsupportedScopeError)
                )
                else f"{type(exc).__name__}: unavailable or invalid tool evidence"
            )
            if tools.case:
                tools.source_blockers.append(f"{d.action}: {reason}")
            tools.failure = reason
            tools.add("tool_rejection", reason)
            event("blocked", d.action, detail=reason, since=before)
        return {"stopped": False}

    def review_report(state: State) -> State:
        nonlocal report, exhibits, revising, escalated, corrected
        if reviewer is None or escalated or not (tools.plan or tools.gov or tools.inv):
            return {"stopped": True}
        if monotonic() >= start + req.timeout_seconds or (revising and not corrected):
            escalated = True
            return {"stopped": True}
        stopped = bool(tools.source_blockers or blockers or tools.failure)
        try:
            draft, _ = material(tools, audit=corrected, stopped=stopped)
            event("verifying", detail=f"Independent model review {len(reviews)}")
            review, exhibits = verify(
                tools,
                draft,
                reviewer,
                run_id,
                req.max_cost_usd,
                start + req.timeout_seconds,
                len(reviews),
                stopped=stopped,
            )
        except (
            AgentLimitError,
            PreparationError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
        ) as exc:
            reason = (
                str(exc)
                if isinstance(exc, (AgentLimitError, PreparationError))
                else "Incomplete or malformed verification evidence"
            )
            blockers.append(reason)
            event("blocked", "verify", detail=reason)
            escalated = True
            return {"stopped": True}
        reviews.append(review)
        event("reviewed", "verify", call=review.call, review=review)
        if not review.rejected:
            report = draft
            return {"stopped": True}
        if review.round >= 2 or steps >= req.max_steps:
            blockers.append("Verification revision or planner step limit reached")
            escalated = True
            return {"stopped": True}
        revising = True
        corrected = False
        event(
            "revising", detail=" | ".join(f"{r.claim_id}: {r.correction}" for r in review.rejected)
        )
        return {"stopped": False}

    graph = StateGraph(State)
    graph.add_node("select", select)
    graph.add_node("act", act)
    graph.add_node("verify", review_report)
    graph.add_edge(START, "select")
    graph.add_conditional_edges("select", lambda s: "verify" if s.get("stopped") else "act")
    graph.add_conditional_edges("act", lambda s: "verify" if s.get("stopped") else "select")
    graph.add_conditional_edges("verify", lambda s: END if s.get("stopped") else "select")
    graph.compile().invoke({"stopped": False}, config={"recursion_limit": 2 * req.max_steps + 10})
    blockers.extend(tools.source_blockers)
    plan = tools.plan
    status = report.verdict if report else "blocked"
    if status == "blocked":
        if tools.failure:
            blockers.append(tools.failure)
        if plan and plan.readiness not in (Readiness.READY, Readiness.READY_WITH_SWAP):
            blockers.extend(f.detail for f in plan.findings if not f.passed)
            blockers.extend(
                f"Uncovered {v.raw} {v.asset.symbol} base units"
                for v in (*plan.shortfalls, *plan.constraint_shortfalls)
            )
        if tools.gov and not tools.bill:
            blockers.append(
                f"No single supported outstanding native transfer in proposal state {tools.gov.proposal.state.value}"
            )
        if not blockers:
            blockers.append("Insufficient evidence for the requested payment or simulation")
    if report is None:
        blockers.append(
            "Independent verification incomplete"
            if reviewer
            else "Independent verifier unavailable"
        )
    event("finished", detail=status)
    paid, held = ledger.totals(run_id)
    return InvestigationResult(
        run_id=run_id,
        report=report,
        reviews=tuple(reviews),
        verification_evidence=exhibits,
        verification_status="verified" if report else "escalated",
        status=status,
        blockers=tuple(dict.fromkeys(blockers)),
        evidence=tuple(tools.refs.values()),
        trace=tuple(events),
        latency_ms=int((monotonic() - start) * 1000),
        provider="nvidia" if nvidia else "openai",
        nvidia_requests=ledger.nvidia_count(run_id) if nvidia else 0,
        openai_cost_usd=Decimal(paid) / NANO,
        outstanding_reservation_usd=Decimal(held) / NANO,
        request=req,
        attempts=tuple(tools.attempts),
        captured_quotes=tuple(r for qs in tools.quotes.values() for r in qs),
        plan=plan,
        funding_inputs=tools.inputs if not tools.case else None,
        prepared=tools.prepared,
        simulation=tools.sim,
    )

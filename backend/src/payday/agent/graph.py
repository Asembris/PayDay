"""LangGraph orchestration foundation.

M1 wires only deterministic nodes: the graph selects open obligations and audits their evidence.
Later milestones grow this into an adaptive loop (investigate, select tools, plan, verify, bounded
revision) behind the same state. No node may sign or broadcast transactions.
"""

from __future__ import annotations

from typing import TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from payday.contracts import (
    CaseInputs,
    Denomination,
    ObligationStatus,
    PricingRule,
    Readiness,
    SourceType,
)

PRIMARY_SOURCES = {
    SourceType.ONCHAIN_PROPOSAL,
    SourceType.ONCHAIN_TRANSACTION,
    SourceType.ONCHAIN_ACCOUNT,
    SourceType.GOVERNANCE_FORUM,
}


class AuditIssue(TypedDict):
    obligation_id: str
    code: str
    message: str


class PaydayState(TypedDict, total=False):
    # Only replay-safe inputs enter agent state; ground truth is never passed to the graph.
    inputs: CaseInputs
    open_obligation_ids: list[str]
    issues: list[AuditIssue]
    readiness: Readiness


def select_open_obligations(state: PaydayState) -> PaydayState:
    """Obligations that still need settlement as of the case's point in time."""
    inputs = state["inputs"]
    open_ids = [
        o.id
        for o in inputs.obligations
        if o.status is not ObligationStatus.REJECTED
        and (o.executed_at is None or o.executed_at > inputs.as_of)
    ]
    return {"open_obligation_ids": open_ids}


def audit_evidence(state: PaydayState) -> PaydayState:
    """Deterministic checks that block a readiness verdict until a human resolves them."""
    inputs = state["inputs"]
    evidence = {e.id: e for e in inputs.evidence}
    issues: list[AuditIssue] = []
    for o in inputs.obligations:
        if o.id not in state.get("open_obligation_ids", []):
            continue
        if o.status is not ObligationStatus.HYPOTHETICAL and not any(
            evidence[i].source_type in PRIMARY_SOURCES for i in o.evidence_ids
        ):
            issues.append(
                {
                    "obligation_id": o.id,
                    "code": "no_primary_evidence",
                    "message": "No primary (on-chain or governance) source supports this obligation.",
                }
            )
        if o.status is ObligationStatus.PROPOSED:
            issues.append(
                {
                    "obligation_id": o.id,
                    "code": "not_approved",
                    "message": "Proposed only; no successful on-chain vote.",
                }
            )
        if o.denomination is Denomination.USD and o.pricing_rule is PricingRule.UNSPECIFIED:
            issues.append(
                {
                    "obligation_id": o.id,
                    "code": "pricing_rule_unspecified",
                    "message": "USD amount with no stated rule for converting to the settlement asset.",
                }
            )
        if o.pricing_rule is PricingRule.REDEMPTION_PROCEEDS and not any(
            r.input.asset == o.denomination_asset
            and r.input.ui == o.amount
            and r.net_output.asset == o.settlement_asset
            for r in inputs.staking_redemptions
        ):
            issues.append(
                {
                    "obligation_id": o.id,
                    "code": "redemption_terms_unavailable",
                    "message": "Redemption rate, fee and spendable settlement timing are unverified.",
                }
            )
        if any(
            q.output_asset == o.settlement_asset
            and (
                o.denomination_asset is None
                or (q.input.asset == o.denomination_asset and q.input.ui == o.amount)
            )
            for q in inputs.historical_quotes
        ):
            issues.append(
                {
                    "obligation_id": o.id,
                    "code": "historical_quote_unavailable",
                    "message": "Historical DEX liquidity is unknown for the requested conversion.",
                }
            )
        if o.payee.address is None:
            issues.append(
                {
                    "obligation_id": o.id,
                    "code": "payee_unknown",
                    "message": "Payee address is not published.",
                }
            )
    if issues:
        return {"issues": issues, "readiness": Readiness.UNDETERMINED}
    return {"issues": issues}


def build_graph() -> CompiledStateGraph[PaydayState, None, PaydayState, PaydayState]:
    g = StateGraph(PaydayState)
    g.add_node("select_open_obligations", select_open_obligations)
    g.add_node("audit_evidence", audit_evidence)
    g.add_edge(START, "select_open_obligations")
    g.add_edge("select_open_obligations", "audit_evidence")
    g.add_edge("audit_evidence", END)
    return g.compile()


def run_audit(inputs: CaseInputs) -> PaydayState:
    result = build_graph().invoke({"inputs": inputs})
    return cast(PaydayState, result)

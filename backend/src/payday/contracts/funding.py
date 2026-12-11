"""Funding plans: advisory, never executable by Payday itself."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import Field

from payday.contracts.common import Frozen, TokenAmount, UtcDatetime


class Readiness(StrEnum):
    READY = "ready"  # settlement asset already on hand within policy
    READY_WITH_SWAP = "ready_with_swap"  # coverable via swaps that pass policy
    AT_RISK = "at_risk"  # coverable only by breaching a policy limit
    INSUFFICIENT = "insufficient"  # cannot be covered from treasury holdings
    UNDETERMINED = "undetermined"  # missing or stale evidence


class LegAction(StrEnum):
    USE_EXISTING = "use_existing"
    SWAP = "swap"


class FundingLeg(Frozen):
    action: LegAction
    source: TokenAmount
    expected_output: TokenAmount
    quote_evidence_id: str | None = None


class PolicyFinding(Frozen):
    rule: str
    passed: bool
    detail: str


class FundingPlan(Frozen):
    obligation_id: str
    policy_id: str
    computed_at: UtcDatetime
    readiness: Readiness
    required: TokenAmount
    legs: tuple[FundingLeg, ...] = ()
    shortfall_ui: Decimal = Field(Decimal(0), ge=0)
    findings: tuple[PolicyFinding, ...] = ()
    assumptions: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    executable: Literal[False] = False  # structural guarantee: plans are never signed here

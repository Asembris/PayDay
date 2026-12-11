"""Funding plans: advisory, never executable by Payday itself.

A plan covers one or more obligations at once (aggregated per settlement asset). Readiness
verdicts of ``ready``/``ready_with_swap`` are only constructible when, for every required asset,
the *guaranteed* output of the legs covers the requirement, reserves stay intact, no holding is
sold beyond policy, and every quote is fresh relative to ``computed_at``.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from payday.contracts.common import Asset, Frozen, TokenAmount, UtcDatetime
from payday.contracts.conversion import StakingRedemption
from payday.contracts.policy import TreasuryPolicy
from payday.money import mul


class Readiness(StrEnum):
    READY = "ready"  # settlement assets already on hand within policy
    READY_WITH_SWAP = "ready_with_swap"  # coverable via swaps that pass policy
    READY_WITH_REDEMPTION = "ready_with_redemption"
    AT_RISK = "at_risk"  # a binding policy rule prevents a considered allocation
    INSUFFICIENT = "insufficient"  # cannot be covered from treasury holdings
    UNDETERMINED = "undetermined"  # missing, stale or contradictory evidence


class LegAction(StrEnum):
    USE_EXISTING = "use_existing"
    SWAP = "swap"
    REDEEM = "redeem"


def asset_key(asset: Asset) -> str:
    return asset.mint or "native:SOL"


class FundingLeg(Frozen):
    action: LegAction
    source: TokenAmount
    expected_output: TokenAmount
    min_output: TokenAmount = Field(description="Guaranteed floor; equals source for use_existing")
    quote_evidence_id: str | None = None
    quote_observed_at: UtcDatetime | None = None
    redemption: StakingRedemption | None = None

    @model_validator(mode="after")
    def _shape(self) -> FundingLeg:
        if self.min_output.asset != self.expected_output.asset:
            raise ValueError("min_output and expected_output must be the same asset")
        if self.min_output.raw > self.expected_output.raw:
            raise ValueError("min_output cannot exceed expected_output")
        if self.action is LegAction.REDEEM:
            if (
                self.redemption is None
                or self.quote_evidence_id
                or self.quote_observed_at
                or self.source != self.redemption.input
                or self.expected_output != self.redemption.net_output
                or self.min_output != self.expected_output
            ):
                raise ValueError("Redemption leg must reconcile to protocol evidence")
        elif self.redemption is not None:
            raise ValueError("Only a redemption leg can use protocol redemption terms")
        elif self.action is LegAction.USE_EXISTING:
            if not (self.source == self.expected_output == self.min_output):
                raise ValueError("use_existing legs move the source amount unchanged")
            if self.quote_evidence_id or self.quote_observed_at:
                raise ValueError("use_existing legs have no quote")
        else:
            if self.source.asset == self.expected_output.asset:
                raise ValueError("swap legs change asset")
            if not (self.quote_evidence_id and self.quote_observed_at):
                raise ValueError("swap legs must cite a quote and its observation time")
        return self


class PolicyFinding(Frozen):
    rule: str
    passed: bool
    detail: str


class FundingPlan(Frozen):
    obligation_ids: tuple[str, ...] = Field(min_length=1, description="Aggregated obligations")
    policy: TreasuryPolicy
    computed_at: UtcDatetime
    readiness: Readiness
    available: tuple[TokenAmount, ...] = Field(description="Holdings considered, one per asset")
    requirements: tuple[TokenAmount, ...] = Field(
        description="Aggregate resolved requirement per settlement asset"
    )
    legs: tuple[FundingLeg, ...] = ()
    fee_budget_lamports: int = Field(0, ge=0)
    shortfalls: tuple[TokenAmount, ...] = ()
    constraint_shortfalls: tuple[TokenAmount, ...] = Field(
        (),
        description="Additional observed balance needed for fees, reserves or required protocol inputs",
    )
    findings: tuple[PolicyFinding, ...] = ()
    assumptions: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    executable: Literal[False] = False  # structural guarantee: plans are never signed here

    @model_validator(mode="after")
    def _ready_means_guaranteed(self) -> FundingPlan:
        for name, amounts in (("available", self.available), ("requirements", self.requirements)):
            keys = [asset_key(a.asset) for a in amounts]
            if len(keys) != len(set(keys)):
                raise ValueError(f"{name} must list each asset once")
        if self.readiness not in (
            Readiness.READY,
            Readiness.READY_WITH_SWAP,
            Readiness.READY_WITH_REDEMPTION,
        ):
            return self

        if self.shortfalls or self.constraint_shortfalls or not self.requirements:
            raise ValueError("a ready plan cannot have shortfalls")
        swaps = [leg for leg in self.legs if leg.action is LegAction.SWAP]
        redeems = [leg for leg in self.legs if leg.action is LegAction.REDEEM]
        if self.readiness is Readiness.READY_WITH_REDEMPTION and (not redeems or swaps):
            raise ValueError(
                "Redemption readiness requires protocol legs only alongside existing holdings"
            )
        if self.readiness is Readiness.READY and (swaps or redeems):
            raise ValueError("'ready' means no swaps are needed; use 'ready_with_swap'")
        if self.readiness is Readiness.READY_WITH_SWAP and not swaps:
            raise ValueError("'ready_with_swap' needs at least one swap leg")

        max_age = timedelta(seconds=self.policy.max_quote_age_seconds)
        for leg in swaps:
            assert leg.quote_observed_at is not None
            if not timedelta(0) <= self.computed_at - leg.quote_observed_at <= max_age:
                raise ValueError("a ready plan cannot rely on a stale or future-dated quote")

        guaranteed: dict[str, int] = defaultdict(int)
        spent: dict[str, int] = defaultdict(int)
        sold: dict[str, int] = defaultdict(int)
        for leg in self.legs:
            guaranteed[asset_key(leg.min_output.asset)] += leg.min_output.raw
            spent[asset_key(leg.source.asset)] += leg.source.raw
            if leg.action is not LegAction.USE_EXISTING:
                sold[asset_key(leg.source.asset)] += leg.source.raw
        if self.fee_budget_lamports:
            spent["native:SOL"] += self.fee_budget_lamports
        for req in self.requirements:
            if guaranteed[asset_key(req.asset)] < req.raw:
                raise ValueError(
                    f"guaranteed output does not cover the requirement in {req.asset.symbol}"
                )

        available = {asset_key(a.asset): a.raw for a in self.available}
        reserves = {asset_key(r.asset): r.raw for r in self.policy.reserves}
        for key, amount in spent.items():
            if amount + reserves.get(key, 0) > available.get(key, 0):
                raise ValueError(f"plan spends into the reserve or beyond holdings of {key}")
        outflows = {asset_key(req.asset): req.raw for req in self.requirements}
        for key, raw in sold.items():
            outflows[key] = outflows.get(key, 0) + raw
        outflows["native:SOL"] = outflows.get("native:SOL", 0) + self.fee_budget_lamports
        if any(
            outflows.get(asset_key(cap.asset), 0) > cap.raw for cap in self.policy.spending_limits
        ):
            raise ValueError(
                "Cumulative payment, conversion and fee outflow exceeds spending limit"
            )
        for key, amount in sold.items():
            cap = mul(available.get(key, 0), self.policy.max_share_of_holding_sold)
            if amount > cap:
                raise ValueError(f"plan sells more than the policy share of {key}")
        return self

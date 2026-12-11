"""Reproducible demo cases.

A case separates **inputs** (only facts observable at ``as_of``) from **ground truth** (what
happened afterwards). Inputs feed the agent; ground truth is for evaluation only. Validators
reject any input evidence observed after ``as_of`` so replays cannot leak future data.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import Field, model_validator

from payday.contracts.common import Asset, Evidence, Frozen, SourceType, UtcDatetime
from payday.contracts.conversion import HistoricalQuoteUnavailable, StakingRedemption
from payday.contracts.obligations import Obligation, ObligationStatus
from payday.contracts.treasury import TreasurySnapshot


class CaseMode(StrEnum):
    REPLAY = "replay"  # historical: inputs reconstructed as of a past moment
    LIVE = "live"  # current state; no ground truth exists yet


def _unknown_ids(cited: set[str], evidence: tuple[Evidence, ...]) -> list[str]:
    return sorted(cited - {e.id for e in evidence})


class CaseInputs(Frozen):
    """Everything the agent may see. Nothing here may postdate ``as_of``."""

    as_of: UtcDatetime
    as_of_slot: int | None = Field(None, ge=0)
    obligations: tuple[Obligation, ...] = Field(min_length=1)
    treasury: TreasurySnapshot
    evidence: tuple[Evidence, ...] = Field(min_length=1)
    historical_quotes: tuple[HistoricalQuoteUnavailable, ...] = ()
    staking_redemptions: tuple[StakingRedemption, ...] = ()
    notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _no_future_data(self) -> CaseInputs:
        by_id = {e.id: e for e in self.evidence}
        if any(e.use == "evaluation" for e in self.evidence):
            raise ValueError("Evaluation evidence cannot enter agent inputs")
        if any(e.use == "live" and e.retrieved_at > self.as_of for e in self.evidence):
            raise ValueError("Live read completed after the input cutoff")
        if self.as_of_slot is not None:
            slots = [self.treasury.slot, *(e.slot for e in self.evidence)]
            if any(slot is not None and slot > self.as_of_slot for slot in slots):
                raise ValueError("Input slot exceeds cutoff")
        if len(by_id) != len(self.evidence):
            raise ValueError("duplicate evidence ids")
        late = [e.id for e in self.evidence if e.observed_at > self.as_of]
        if late:
            raise ValueError(f"input evidence observed after as_of (future leakage): {late}")
        if self.treasury.as_of > self.as_of:
            raise ValueError("treasury snapshot postdates as_of")
        if any(quote.as_of != self.as_of for quote in self.historical_quotes):
            raise ValueError("Historical quote cutoff must match case cutoff")
        if self.historical_quotes and any(
            e.use == "live" or e.source_type == SourceType.LIQUIDITY_API for e in self.evidence
        ):
            raise ValueError("Historical quote requests cannot be supplemented with live evidence")
        for o in self.obligations:
            if (
                o.status is ObligationStatus.EXECUTED
                and o.executed_at
                and o.executed_at > self.as_of
            ):
                raise ValueError(f"obligation {o.id} is executed after as_of")
        cited: set[str] = set()
        for o in self.obligations:
            cited.update(o.evidence_ids)
        for h in self.treasury.holdings:
            cited.update(h.evidence_ids)
        for e in self.evidence:
            cited.update(e.derived_from)
        for redemption in self.staking_redemptions:
            if redemption.observed_at > self.as_of:
                raise ValueError("Redemption observation postdates as_of")
            for ref in redemption.evidence_ids:
                item = by_id.get(ref)
                if (
                    item is None
                    or item.source_type
                    not in (
                        SourceType.ONCHAIN_ACCOUNT,
                        SourceType.ONCHAIN_TRANSACTION,
                    )
                    or item.observed_at > redemption.observed_at
                ):
                    raise ValueError("Redemption terms require point-in-time on-chain evidence")
        if missing := _unknown_ids(cited, self.evidence):
            raise ValueError(f"unknown evidence ids cited: {missing}")
        return self


class ObligationOutcome(Frozen):
    """What actually happened to an obligation after ``as_of``."""

    obligation_id: str
    executed_at: UtcDatetime | None
    execution_signature: str | None
    settled_asset: Asset | None
    settled_amount: Decimal | None = Field(None, gt=0)
    evidence_ids: tuple[str, ...] = Field(min_length=1)


class GroundTruth(Frozen):
    """Retrospective facts for evaluation. Never part of the agent's inputs."""

    outcomes: tuple[ObligationOutcome, ...] = Field(min_length=1)
    evidence: tuple[Evidence, ...] = Field(min_length=1)
    findings: tuple[str, ...] = ()


class DemoCase(Frozen):
    id: str
    title: str
    summary: str = Field(description="Neutral description; must not reveal ground truth")
    mode: CaseMode
    inputs: CaseInputs
    ground_truth: GroundTruth | None = None

    @model_validator(mode="after")
    def _consistent(self) -> DemoCase:
        if self.mode is CaseMode.REPLAY and self.ground_truth is None:
            raise ValueError("replay cases need ground truth for evaluation")
        if self.mode is CaseMode.LIVE and self.ground_truth is not None:
            raise ValueError("live cases cannot have ground truth")
        if self.ground_truth is None:
            return self
        execution_refs = {
            o.execution_signature for o in self.ground_truth.outcomes if o.execution_signature
        }
        execution_refs.update(
            e.locator
            for e in self.ground_truth.evidence
            if e.source_type is SourceType.ONCHAIN_TRANSACTION and e.locator
        )
        if any(sig in self.inputs.model_dump_json() for sig in execution_refs):
            raise ValueError("Held-out transaction reference in replay inputs")
        if any(
            e.use == "live" or e.source_type is SourceType.LIQUIDITY_API
            for e in self.inputs.evidence
        ):
            raise ValueError("Replay inputs cannot use live observations")
        if any(o.executed_at or o.execution_signature for o in self.inputs.obligations):
            raise ValueError("Replay inputs cannot contain execution outcomes")
        if any(
            out.executed_at and out.executed_at <= self.inputs.as_of
            for out in self.ground_truth.outcomes
        ):
            raise ValueError("Held-out executions must follow replay cutoff")
        input_ids = {e.id for e in self.inputs.evidence}
        truth_ids = {e.id for e in self.ground_truth.evidence}
        if input_ids & truth_ids:
            raise ValueError("ground-truth evidence ids must not reuse input evidence ids")
        obligation_ids = {o.id for o in self.inputs.obligations}
        for out in self.ground_truth.outcomes:
            if out.obligation_id not in obligation_ids:
                raise ValueError(f"outcome for unknown obligation {out.obligation_id}")
        cited = {i for out in self.ground_truth.outcomes for i in out.evidence_ids}
        if missing := _unknown_ids(cited, self.ground_truth.evidence + self.inputs.evidence):
            raise ValueError(f"unknown evidence ids cited: {missing}")
        return self

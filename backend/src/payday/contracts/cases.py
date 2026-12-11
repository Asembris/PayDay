"""Reproducible demo cases bundle obligations, holdings and evidence."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from payday.contracts.common import Evidence, Frozen, UtcDatetime
from payday.contracts.obligations import Obligation
from payday.contracts.treasury import TreasurySnapshot


class CaseMode(StrEnum):
    REPLAY = "replay"  # historical: state reconstructed as of a past moment
    LIVE = "live"  # current state; prices and liquidity fetched at run time


class DemoCase(Frozen):
    id: str
    title: str
    summary: str
    mode: CaseMode
    as_of: UtcDatetime
    obligations: tuple[Obligation, ...] = Field(min_length=1)
    treasury: TreasurySnapshot
    evidence: tuple[Evidence, ...] = Field(min_length=1)
    findings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _evidence_closed(self) -> DemoCase:
        ids = [e.id for e in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence ids")
        known = set(ids)
        cited: set[str] = set()
        for o in self.obligations:
            cited.update(o.evidence_ids)
        for h in self.treasury.holdings:
            cited.update(h.evidence_ids)
        for e in self.evidence:
            cited.update(e.derived_from)
        missing = cited - known
        if missing:
            raise ValueError(f"unknown evidence ids cited: {sorted(missing)}")
        return self

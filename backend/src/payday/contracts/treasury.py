"""Point-in-time treasury holdings."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from payday.contracts.common import Frozen, SolanaAddress, TokenAmount, UtcDatetime


class HoldingsCompleteness(StrEnum):
    """How much of the owner's balance sheet a snapshot covers.

    COMPLETE - every balance of the owner at the slot is included.
    FILTERED - every balance was observed; some were excluded by a stated rule (e.g. unverified mints).
    PARTIAL  - only some balances were reconstructed (typical for historical replays).
    """

    COMPLETE = "complete"
    FILTERED = "filtered"
    PARTIAL = "partial"


class TreasuryHolding(Frozen):
    owner: SolanaAddress
    token_account: SolanaAddress | None = Field(None, description="None for native SOL")
    amount: TokenAmount
    evidence_ids: tuple[str, ...] = Field(min_length=1)


class TreasurySnapshot(Frozen):
    owner: SolanaAddress
    label: str
    as_of: UtcDatetime
    slot: int | None = Field(None, ge=0)
    completeness: HoldingsCompleteness
    holdings: tuple[TreasuryHolding, ...]
    excluded_note: str | None = Field(
        None, description="What is missing or deliberately left out, and why"
    )

    @model_validator(mode="after")
    def _explain_gaps(self) -> TreasurySnapshot:
        if self.completeness is not HoldingsCompleteness.COMPLETE and not self.excluded_note:
            raise ValueError("partial or filtered snapshots must explain what is missing")
        return self

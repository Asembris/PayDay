"""Point-in-time treasury holdings."""

from __future__ import annotations

from pydantic import Field

from payday.contracts.common import Frozen, SolanaAddress, TokenAmount, UtcDatetime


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
    holdings: tuple[TreasuryHolding, ...]
    excluded_note: str | None = Field(
        None, description="What was deliberately left out (e.g. unverified airdropped tokens)"
    )

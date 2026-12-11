"""Unsigned transaction drafts and simulation results (implemented in M4).

Payday may build unsigned transactions and simulate them with signature verification disabled.
It never holds key material, never signs and never broadcasts; ``signed`` and ``broadcast`` are
``Literal[False]`` so a signed or submitted draft cannot be represented at all.
"""

from __future__ import annotations

import base64
import binascii
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator

from payday.contracts.common import Frozen, SolanaAddress, UtcDatetime


class DraftPurpose(StrEnum):
    FUNDING_SWAP = "funding_swap"
    OBLIGATION_PAYMENT = "obligation_payment"


class SimulationResult(Frozen):
    simulated_at: UtcDatetime
    slot: int = Field(ge=0)
    error: str | None = None
    units_consumed: int | None = Field(None, ge=0)
    logs: tuple[str, ...] = ()
    sig_verify: Literal[False] = False  # simulation never checks or needs real signatures
    replace_recent_blockhash: Literal[True] = True

    @property
    def succeeded(self) -> bool:
        return self.error is None


class UnsignedTransactionDraft(Frozen):
    id: str
    purpose: DraftPurpose
    funding_leg_or_obligation_id: str
    fee_payer: SolanaAddress
    required_signers: tuple[SolanaAddress, ...] = Field(min_length=1)
    message_base64: str = Field(description="Serialized, unsigned transaction message")
    simulation: SimulationResult | None = None
    evidence_ids: tuple[str, ...] = ()
    signed: Literal[False] = False
    broadcast: Literal[False] = False

    @field_validator("message_base64")
    @classmethod
    def _decodable(cls, v: str) -> str:
        try:
            base64.b64decode(v, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("message_base64 is not valid base64") from exc
        return v

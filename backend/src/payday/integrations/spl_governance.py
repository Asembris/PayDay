"""Read-only decoder for SPL-Governance ``ProposalV2`` accounts (Borsh layout, account type 14).

Jito DAO runs a deployment of SPL Governance at ``JITO_GOVERNANCE_PROGRAM``. Only the fields Payday
needs are surfaced; the decoder is pure and tested against recorded mainnet account bytes.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

JITO_GOVERNANCE_PROGRAM = "jtogvBNH3WBSWDYD5FJfQP2ZxNTuf82zL8GkEhPeaJx"
PROPOSAL_V2 = 14
PROPOSAL_TRANSACTION_V2 = 13

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58encode(data: bytes) -> str:
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def b58decode(value: str) -> bytes:
    n = 0
    for char in value:
        n = n * 58 + _B58.index(char)
    return bytes(len(value) - len(value.lstrip("1"))) + n.to_bytes((n.bit_length() + 7) // 8, "big")


class ProposalState(StrEnum):
    DRAFT = "Draft"
    SIGNING_OFF = "SigningOff"
    VOTING = "Voting"
    SUCCEEDED = "Succeeded"
    EXECUTING = "Executing"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"
    DEFEATED = "Defeated"
    EXECUTING_WITH_ERRORS = "ExecutingWithErrors"
    VETOED = "Vetoed"


_STATES = list(ProposalState)


@dataclass(frozen=True)
class ProposalOption:
    label: str
    vote_weight: int
    transactions_executed: int
    transactions_count: int


@dataclass(frozen=True)
class Proposal:
    governance: str
    governing_token_mint: str
    state: ProposalState
    options: tuple[ProposalOption, ...]
    deny_vote_weight: int | None
    draft_at: datetime
    voting_at: datetime | None
    voting_completed_at: datetime | None
    executing_at: datetime | None
    closed_at: datetime | None
    name: str
    description_link: str

    @property
    def all_transactions_executed(self) -> bool:
        total = sum(o.transactions_count for o in self.options)
        return total > 0 and all(
            o.transactions_executed == o.transactions_count for o in self.options
        )


class BorshReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def _unpack(self, fmt: str) -> int:
        size = struct.calcsize(fmt)
        if self.offset + size > len(self.data):
            raise ValueError("unexpected end of account data")
        (value,) = struct.unpack_from(fmt, self.data, self.offset)
        self.offset += size
        return int(value)

    def u8(self) -> int:
        return self._unpack("<B")

    def u16(self) -> int:
        return self._unpack("<H")

    def u32(self) -> int:
        return self._unpack("<I")

    def u64(self) -> int:
        return self._unpack("<Q")

    def i64(self) -> int:
        return self._unpack("<q")

    def pubkey(self) -> str:
        if self.offset + 32 > len(self.data):
            raise ValueError("unexpected end of account data")
        v = b58encode(self.data[self.offset : self.offset + 32])
        self.offset += 32
        return v

    def blob(self) -> bytes:
        size = self.u32()
        if self.offset + size > len(self.data):
            raise ValueError("instruction overruns account data")
        value = self.data[self.offset : self.offset + size]
        self.offset += size
        return value

    def string(self) -> str:
        n = self.u32()
        if self.offset + n > len(self.data):
            raise ValueError("string overruns account data")
        v = self.data[self.offset : self.offset + n].decode("utf-8", "replace")
        self.offset += n
        return v

    def opt_u64(self) -> int | None:
        return self.u64() if self.u8() else None

    def opt_u32(self) -> int | None:
        return self.u32() if self.u8() else None

    def opt_ts(self) -> datetime | None:
        return _ts(self.i64()) if self.u8() else None


def _ts(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def decode_proposal(data: bytes) -> Proposal:
    r = BorshReader(data)
    if (account_type := r.u8()) != PROPOSAL_V2:
        raise ValueError(f"not a ProposalV2 account (type {account_type})")
    governance = r.pubkey()
    mint = r.pubkey()
    state = _STATES[r.u8()]
    r.pubkey()  # token_owner_record
    r.u8()  # signatories_count
    r.u8()  # signatories_signed_off_count
    if (
        r.u8() == 1
    ):  # VoteType::MultiChoice: choice_type, min/max voter options, max winning (u8 each)
        r.offset += 4
    options = []
    for _ in range(r.u32()):
        label = r.string()
        weight = r.u64()
        r.u8()  # vote_result
        executed = r.u16()
        count = r.u16()
        r.u16()  # transactions_next_index
        options.append(ProposalOption(label, weight, executed, count))
    deny = r.opt_u64()
    r.opt_u64()  # veto_vote_weight
    r.opt_u64()  # abstain_vote_weight
    r.opt_ts()  # start_voting_at
    draft_at = _ts(r.i64())
    r.opt_ts()  # signing_off_at
    voting_at = r.opt_ts()
    r.opt_u64()  # voting_at_slot
    voting_completed_at = r.opt_ts()
    executing_at = r.opt_ts()
    closed_at = r.opt_ts()
    r.u8()  # execution_flags
    r.opt_u64()  # max_vote_weight
    r.opt_u32()  # max_voting_time
    if r.u8():  # Option<VoteThreshold>
        if r.u8() != 2:  # YesVotePercentage / QuorumPercentage carry a u8; Disabled does not
            r.u8()
    r.offset += 64  # reserved
    name = r.string()
    link = r.string()
    return Proposal(
        governance=governance,
        governing_token_mint=mint,
        state=state,
        options=tuple(options),
        deny_vote_weight=deny,
        draft_at=draft_at,
        voting_at=voting_at,
        voting_completed_at=voting_completed_at,
        executing_at=executing_at,
        closed_at=closed_at,
        name=name,
        description_link=link,
    )

"""Export fixed transfer instructions for prospective Jito SPL Governance inclusion."""

import base64
import hashlib
import json
import struct
from typing import Literal

from pydantic import model_validator
from solders.pubkey import Pubkey

from payday.contracts.common import Frozen, SolanaAddress, UtcDatetime
from payday.funding_market import FundingInputs
from payday.integrations.assets import SYSTEM
from payday.integrations.provider import Providers
from payday.integrations.spl_governance import (
    JITO_GOVERNANCE_PROGRAM,
    PROPOSAL_TRANSACTION_V2,
    BorshReader,
    decode_proposal,
)
from payday.integrations.tiprouter import TREASURY
from payday.simulation import SimulationReport, reconcile
from payday.transaction_tools import (
    InstructionTrace,
    Prepared,
    Receipt,
    build_drafts,
    pk,
    require,
    rpc_receipt,
    validate_plan,
)

GOVERNANCE = "8cEhMTswovtkzQKWZx7h66bL2ZKF8fBADyzfL6MPt4PK"


def instruction_bytes(ix: InstructionTrace) -> bytes:
    payload = base64.b64decode(ix.data, validate=True)
    return (
        bytes(pk(ix.program_id))
        + struct.pack("<I", len(ix.accounts))
        + b"".join(bytes(pk(a.pubkey)) + bytes([a.is_signer, a.is_writable]) for a in ix.accounts)
        + struct.pack("<I", len(payload))
        + payload
    )


class GovernanceInstruction(Frozen):
    instruction: InstructionTrace
    borsh_base64: str
    sha256: str

    @model_validator(mode="after")
    def _check(self) -> "GovernanceInstruction":
        raw = instruction_bytes(self.instruction)
        if (
            base64.b64decode(self.borsh_base64, validate=True) != raw
            or hashlib.sha256(raw).hexdigest() != self.sha256
        ):
            raise ValueError("Governance instruction bytes or integrity digest mismatch")
        return self


class GovernanceExport(Frozen):
    program: SolanaAddress = JITO_GOVERNANCE_PROGRAM
    governance: SolanaAddress = GOVERNANCE
    treasury: SolanaAddress = TREASURY
    realm: SolanaAddress
    governance_bump: int
    treasury_bump: int
    finalized_slot: int
    authority_read: Receipt
    hypothetical: bool
    simulation_slot: int
    simulated_at: UtcDatetime
    simulation_sha256: str
    draft_id: str
    instructions: tuple[GovernanceInstruction, ...]
    compatibility: Literal["fixed_instructions_pda_signers_verified"] = (
        "fixed_instructions_pda_signers_verified"
    )
    approval: Literal["prospective_no_matching_proposal_checked"] = (
        "prospective_no_matching_proposal_checked"
    )
    executed: Literal[False] = False


def authority_read(api: Providers) -> Receipt:
    return rpc_receipt(
        api,
        "getMultipleAccounts",
        [
            [GOVERNANCE, TREASURY],
            {"encoding": "base64", "commitment": "finalized"},
        ],
    )


def export_instructions(
    x: FundingInputs, p: Prepared, report: SimulationReport, authority: Receipt
) -> GovernanceExport:
    require(x.inputs.treasury.owner == TREASURY, "governance_scope", "Unknown native treasury PDA")
    require(
        report.verified
        and len(p.drafts) == len(report.checks) == 1
        and not p.builder
        and not p.additional_builders,
        "governance_terms",
        "Only directly funded fixed transfers with one verified atomic receipt are exportable",
    )
    authority = Receipt.model_validate_json(authority.model_dump_json())
    p = Prepared.model_validate_json(p.model_dump_json())
    report = SimulationReport.model_validate_json(report.model_dump_json())
    check = report.checks[0]
    bank_slot = json.loads(check.rpc.response_json)["context"]["slot"]
    require(
        check.simulation.slot == bank_slot
        and check.simulation.simulated_at == check.rpc.observed_at,
        "governance_simulation",
        "Recorded bank slot or timestamp differs from receipt",
    )
    read = validate_plan(x, p.plan, check.rpc.observed_at)
    require(
        read is None and build_drafts(x, p.plan, read, None, None, p.block) == p.drafts,
        "governance_draft",
        "Payment instructions differ from validated fixed terms",
    )
    draft = p.drafts[0]
    effects = reconcile(x, p.plan, draft, None, check.rpc, check.account_read, check.rent_read)
    require(
        check.draft_id == draft.id and effects == check.effects,
        "governance_simulation",
        "Simulation evidence mismatch",
    )
    require(
        authority.operation == "getMultipleAccounts"
        and json.loads(authority.request_json)
        == [[GOVERNANCE, TREASURY], {"encoding": "base64", "commitment": "finalized"}],
        "governance_read",
        "Expected a finalized Jito authority read",
    )
    result = json.loads(authority.response_json)
    governance, treasury = result["value"]
    require(
        bool(governance and treasury)
        and governance["owner"] == JITO_GOVERNANCE_PROGRAM
        and not governance["executable"]
        and treasury["owner"] == SYSTEM
        and not treasury["executable"]
        and treasury["data"] == ["", "base64"],
        "governance_authority",
        "Incorrect governance or treasury ownership",
    )
    data = base64.b64decode(governance["data"][0], validate=True)
    require(
        len(data) >= 65 and data[0] == 18, "governance_type", "Expected SPL GovernanceV2 account"
    )
    realm = Pubkey.from_bytes(data[1:33])
    program = pk(JITO_GOVERNANCE_PROGRAM)
    gov, bump = Pubkey.find_program_address(
        [b"account-governance", bytes(realm), data[33:65]], program
    )
    native, native_bump = Pubkey.find_program_address([b"native-treasury", bytes(gov)], program)
    require(
        str(gov) == GOVERNANCE and str(native) == TREASURY,
        "governance_seeds",
        "Authority PDA derivation mismatch",
    )
    exports = []
    for ix in draft.instructions:
        require(
            all(a.pubkey == TREASURY for a in ix.accounts if a.is_signer),
            "governance_signer",
            "Instruction needs an external signer",
        )
        raw = instruction_bytes(ix)
        exports.append(
            GovernanceInstruction(
                instruction=ix,
                borsh_base64=base64.b64encode(raw).decode(),
                sha256=hashlib.sha256(raw).hexdigest(),
            )
        )
    return GovernanceExport(
        realm=str(realm),
        governance_bump=bump,
        treasury_bump=native_bump,
        finalized_slot=result["context"]["slot"],
        authority_read=authority,
        simulation_sha256=check.rpc.sha256,
        hypothetical=any(o.status.value == "hypothetical" for o in x.inputs.obligations),
        simulation_slot=bank_slot,
        simulated_at=check.rpc.observed_at,
        draft_id=draft.id,
        instructions=tuple(exports),
    )


class AuthorizationPreflight(Frozen):
    proposal: SolanaAddress
    proposal_transaction: SolanaAddress
    proposal_state: str
    matches_instructions: bool
    blockers: tuple[str, ...]
    accounts: Receipt
    execution_authorized: Literal[False] = False


def check_candidate(
    api: Providers,
    packet: GovernanceExport,
    proposal: str,
    option: int,
    index: int,
) -> AuthorizationPreflight:
    transaction, _ = Pubkey.find_program_address(
        [b"governance", bytes(pk(proposal)), struct.pack("<B", option), struct.pack("<H", index)],
        pk(JITO_GOVERNANCE_PROGRAM),
    )
    receipt = rpc_receipt(
        api,
        "getMultipleAccounts",
        [
            [proposal, str(transaction)],
            {
                "encoding": "base64",
                "commitment": "finalized",
                "minContextSlot": packet.finalized_slot,
            },
        ],
    )
    proposal_account, tx = json.loads(receipt.response_json)["value"]
    require(
        bool(proposal_account) and proposal_account["owner"] == JITO_GOVERNANCE_PROGRAM,
        "governance_proposal",
        "Missing proposal or unsupported owner",
    )
    state = decode_proposal(base64.b64decode(proposal_account["data"][0], validate=True))
    blockers = []
    if state.governance != GOVERNANCE:
        blockers.append("Proposal belongs to a different governance authority")
    if state.state.value not in ("Succeeded", "Executing", "ExecutingWithErrors"):
        blockers.append("Proposal state does not permit a new execution")
    matches = False
    if tx and tx["owner"] == JITO_GOVERNANCE_PROGRAM:
        r = BorshReader(base64.b64decode(tx["data"][0], validate=True))
        require(
            r.u8() == PROPOSAL_TRANSACTION_V2
            and r.pubkey() == proposal
            and r.u8() == option
            and r.u16() == index,
            "proposal_transaction",
            "Stored transaction identity differs from the derived address",
        )
        r.u32()
        count = r.u32()
        expected = b"".join(
            base64.b64decode(ix.borsh_base64, validate=True) for ix in packet.instructions
        )
        matches = (
            count == len(packet.instructions)
            and r.data[r.offset : r.offset + len(expected)] == expected
        )
        if matches:
            r.offset += len(expected)
            if r.opt_ts() is not None or r.u8() != 0:
                blockers.append("Stored transaction has an execution disposition")
    if not matches:
        blockers.append("No matching ordered instruction bytes in the candidate transaction")
    if not blockers:
        blockers.append(
            "Winning option, governance hold-up and runtime execution eligibility require governance validation"
        )
    return AuthorizationPreflight(
        proposal=proposal,
        proposal_transaction=str(transaction),
        proposal_state=state.state.value,
        matches_instructions=matches,
        blockers=tuple(blockers),
        accounts=receipt,
    )

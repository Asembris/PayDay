"""Prepare atomic fixed treasury payments with bounded SPL ExactIn funding swaps."""

import base64
import hashlib
import json
import struct
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from pydantic import AliasChoices, Field, model_validator
from solders.address_lookup_table_account import AddressLookupTable, AddressLookupTableAccount
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.message import CompileError, MessageV0, to_bytes_versioned
from solders.pubkey import Pubkey

from payday.contracts import (
    CaseMode,
    Denomination,
    DraftPurpose,
    FundingPlan,
    LegAction,
    QuoteRead,
    Readiness,
)
from payday.contracts.common import Frozen, SolanaAddress, UtcDatetime
from payday.contracts.transactions import UnsignedTransactionDraft
from payday.funding import evaluate
from payday.funding_market import FundingInputs
from payday.integrations.assets import ASSETS, SPL, SYSTEM
from payday.integrations.provider import Providers
from payday.integrations.tiprouter import TREASURY
from payday.money import to_base_units

ATA = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
JUP = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"
BUDGET = "ComputeBudget111111111111111111111111111111"
TABLE = "AddressLookupTab1e1111111111111111111111111"
pk = Pubkey.from_string


class PreparationError(ValueError):
    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(detail)


def require(test: bool, code: str, detail: str) -> None:
    if not test:
        raise PreparationError(code, detail)


def canonical(value: Any) -> str:
    return json.dumps(value, default=str, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Receipt(Frozen):
    operation: str
    observed_at: UtcDatetime
    request_json: str
    response_json: str
    sha256: str

    @model_validator(mode="after")
    def _integrity(self) -> "Receipt":
        if self.sha256 != digest(
            canonical(
                [
                    self.operation,
                    self.observed_at.isoformat(),
                    self.request_json,
                    self.response_json,
                ]
            )
        ):
            raise ValueError("Instruction or RPC receipt integrity mismatch")
        return self

    @classmethod
    def capture(cls, operation: str, request: str, response: str) -> "Receipt":
        observed = datetime.now(UTC)
        return cls(
            operation=operation,
            observed_at=observed,
            request_json=request,
            response_json=response,
            sha256=digest(canonical([operation, observed.isoformat(), request, response])),
        )


class Account(Frozen):
    pubkey: SolanaAddress
    is_signer: bool = Field(strict=True, validation_alias=AliasChoices("is_signer", "isSigner"))
    is_writable: bool = Field(
        strict=True, validation_alias=AliasChoices("is_writable", "isWritable")
    )


class InstructionTrace(Frozen):
    program_id: SolanaAddress = Field(validation_alias=AliasChoices("program_id", "programId"))
    accounts: tuple[Account, ...]
    data: str
    evidence_ids: tuple[str, ...] = Field(min_length=1)

    def instruction(self) -> Instruction:
        return Instruction(
            pk(self.program_id),
            base64.b64decode(self.data, validate=True),
            [AccountMeta(pk(a.pubkey), a.is_signer, a.is_writable) for a in self.accounts],
        )


class Draft(UnsignedTransactionDraft):
    instructions: tuple[InstructionTrace, ...]
    account_keys: tuple[str, ...]
    wire_base64: str
    authority: Literal[
        "governance_pda", "off_curve_authority_unverified", "external_signature_required"
    ]
    authorized: Literal[False] = False

    @model_validator(mode="after")
    def _unsigned_message(self) -> "Draft":
        payload = base64.b64decode(self.message_base64, validate=True)
        wire = base64.b64decode(self.wire_base64, validate=True)
        if (
            not payload.startswith(bytes([128, 1]))
            or wire != bytes([1]) + bytes(64) + payload
            or len(wire) > 1232
        ):
            raise ValueError(
                "Draft bytes must encode exactly one null signature and the recorded v0 message"
            )
        message = MessageV0.from_bytes(payload[1:])
        message.sanitize()
        if (
            str(message.account_keys[0]) != self.fee_payer
            or self.required_signers != (self.fee_payer,)
            or self.id != hashlib.sha256(payload).hexdigest()
        ):
            raise ValueError("Draft message hash or signer mismatch")
        return self


class Prepared(Frozen):
    plan: FundingPlan
    block: Receipt
    tables: Receipt | None
    builder: Receipt | None
    additional_builders: tuple[Receipt, ...] = ()
    drafts: tuple[Draft, ...]


def ata(owner: str, mint: str) -> str:
    return str(
        Pubkey.find_program_address([bytes(pk(owner)), bytes(pk(SPL)), bytes(pk(mint))], pk(ATA))[0]
    )


def trace(
    program: str, accounts: list[tuple[str, bool, bool]], data: bytes, refs: tuple[str, ...]
) -> InstructionTrace:
    return InstructionTrace(
        program_id=program,
        accounts=tuple(Account(pubkey=k, is_signer=s, is_writable=w) for k, s, w in accounts),
        data=base64.b64encode(data).decode(),
        evidence_ids=refs,
    )


def payment_instructions(x: FundingInputs, plan: FundingPlan) -> tuple[InstructionTrace, ...]:
    return tuple(ix for n in range(len(x.inputs.obligations)) for ix in _payment(x, plan, n))


def _payment(x: FundingInputs, plan: FundingPlan, index: int) -> tuple[InstructionTrace, ...]:
    o = x.inputs.obligations[index]
    payer = x.inputs.treasury.owner
    payee = o.payee.address
    assert payee is not None
    req = plan.requirements[0]
    refs = o.evidence_ids
    require(payee != payer, "self_payment", "Recipient equals the treasury")
    if req.asset.is_native_sol:
        return (
            trace(
                SYSTEM,
                [(payer, True, True), (payee, False, True)],
                struct.pack("<IQ", 2, to_base_units(o.amount, req.asset.decimals)),
                refs,
            ),
        )
    mint = req.asset.mint
    assert mint is not None
    src, dst = ata(payer, mint), ata(payee, mint)
    # Idempotent creation is charged only when the destination ATA is absent.
    create = trace(
        ATA,
        [
            (payer, True, True),
            (dst, False, True),
            (payee, False, False),
            (mint, False, False),
            (SYSTEM, False, False),
            (SPL, False, False),
        ],
        bytes([1]),
        refs,
    )
    transfer = trace(
        SPL,
        [(src, False, True), (mint, False, False), (dst, False, True), (payer, True, False)],
        struct.pack("<BQB", 12, to_base_units(o.amount, req.asset.decimals), req.asset.decimals),
        refs,
    )
    return create, transfer


type SelectedQuotes = QuoteRead | tuple[QuoteRead, ...] | None


def quote_list(read: SelectedQuotes) -> tuple[QuoteRead, ...]:
    if isinstance(read, QuoteRead):
        return (read,)
    return read or ()


def evidence_slot(x: FundingInputs, reads: tuple[QuoteRead, ...]) -> int:
    return max(
        [r.slot or 0 for r in x.inputs.evidence]
        + [r.slot or 0 for m in x.markets for r in m.refs]
        + [q.quote.context_slot for q in reads]
    )


def validate_plan(x: FundingInputs, plan: FundingPlan, now: datetime) -> SelectedQuotes:
    require(
        not x.inputs.staking_redemptions
        and not any(o.denomination_asset for o in x.inputs.obligations),
        "redemption_unsupported",
        "Protocol redemption instruction construction is unsupported",
    )
    try:
        recomputed = evaluate(x.inputs, CaseMode.LIVE, x.policy, markets=x.markets, quotes=x.quotes)
    except ValueError as exc:
        raise PreparationError(
            "invalid_funding_evidence", "Funding evidence failed integrity or consistency checks"
        ) from exc
    require(
        plan == recomputed,
        "plan_mismatch",
        "Funding plan differs from its verified inputs and policy",
    )
    require(
        plan.readiness in (Readiness.READY, Readiness.READY_WITH_SWAP),
        "funding_blocked",
        f"{plan.readiness}: "
        + ", ".join(
            [
                *(f.detail for f in plan.findings if not f.passed),
                *(
                    f"short {v.raw} {v.asset.symbol} base units"
                    for v in (*plan.shortfalls, *plan.constraint_shortfalls)
                ),
            ]
        ),
    )
    require(
        len(plan.requirements) == 1 and len(x.inputs.obligations) <= 8,
        "portfolio_unsupported",
        "Up to eight fixed payments in a common settlement asset are supported",
    )
    target = plan.requirements[0]
    for o in x.inputs.obligations:
        require(
            o.denomination == Denomination.TOKEN
            and o.status.value in ("approved", "hypothetical")
            and o.payee.address is not None
            and o.settlement_asset == target.asset
            and target.asset != ASSETS["PYUSD"],
            "payment_unsupported",
            "Expected an outstanding fixed SOL or classic SPL payment to a named recipient",
        )
        require(o.due_at is None or now <= o.due_at, "deadline", "Payment deadline elapsed")
    require(
        sum(to_base_units(o.amount, target.asset.decimals) for o in x.inputs.obligations)
        == target.raw,
        "payment_amount",
        "Individual payments do not reconcile to the funding requirement",
    )
    refs = {r.id: r for r in x.inputs.evidence}
    require(
        bool(x.inputs.treasury.holdings)
        and all(refs[k].use == "live" for h in x.inputs.treasury.holdings for k in h.evidence_ids),
        "live_inventory",
        "Transaction preparation requires live owner balances",
    )
    swaps = [leg for leg in plan.legs if leg.action == LegAction.SWAP]
    require(
        len(swaps) <= 4 and len({leg.source.asset for leg in swaps}) == len(swaps),
        "swap_count",
        "At most four distinct funding sources are supported",
    )
    selected = []
    for leg in swaps:
        matches = [q for q in x.quotes if q.evidence.id == leg.quote_evidence_id]
        require(len(matches) == 1, "quote_ambiguous", "Selected leg needs one intact Jupiter quote")
        read = QuoteRead.model_validate_json(matches[0].model_dump_json())
        selected.append(read)
        q = read.quote
        require(
            q.is_fresh(now, x.policy.max_quote_age_seconds) and read.checked_at <= now,
            "quote_expired",
            "Selected quote is stale or future-dated",
        )
        require(
            all(a.mint and a != ASSETS["PYUSD"] for a in (q.input.asset, q.output.asset)),
            "swap_assets",
            "Only classic SPL to SPL ExactIn swaps are supported",
        )
        for m in x.markets:
            if m.asset in (q.input.asset, q.output.asset):
                require(
                    m.check(now, x.policy) is None,
                    "market_stale",
                    "Market observations no longer satisfy the funding policy",
                )
    age = timedelta(seconds=x.policy.max_observation_age_seconds)
    require(
        x.inputs.as_of <= now
        and all(
            timedelta(0) <= now - refs[k].observed_at <= age
            for h in x.inputs.treasury.holdings
            for k in h.evidence_ids
        ),
        "inventory_stale",
        "Live holdings are stale or future-dated",
    )
    # Jupiter and the locally built SPL transfer draw only from canonical treasury ATAs.
    by_account = {h.token_account: h.amount for h in x.inputs.treasury.holdings}
    for leg in plan.legs:
        if leg.source.asset.mint:
            key = ata(x.inputs.treasury.owner, leg.source.asset.mint)
            holding = by_account.get(key)
            require(
                holding is not None
                and holding.asset == leg.source.asset
                and holding.raw >= leg.source.raw,
                "source_ata_balance",
                f"Treasury ATA {key} lacks {leg.source.raw} {leg.source.asset.symbol} base units",
            )
    return tuple(selected) if len(selected) > 1 else (selected[0] if selected else None)


def rpc_receipt(api: Providers, method: str, params: list[Any]) -> Receipt:
    result = api.rpc(method, params)
    options = params[-1]
    if isinstance(options, dict) and "minContextSlot" in options:
        require(
            isinstance(result, dict)
            and isinstance(result.get("context"), dict)
            and type(result["context"].get("slot")) is int
            and result["context"]["slot"] >= options["minContextSlot"],
            "stale_bank",
            "RPC bank precedes the requested evidence slot",
        )
    return Receipt.capture(method, canonical(params), canonical(result))


def swap_instructions(
    x: FundingInputs, read: QuoteRead, builder: Receipt
) -> tuple[InstructionTrace, ...]:
    q = read.quote
    payer = x.inputs.treasury.owner
    request = json.loads(builder.request_json, parse_float=Decimal)
    require(
        builder.operation == "Jupiter /swap/v1/swap-instructions"
        and request
        == {
            "userPublicKey": payer,
            "wrapAndUnwrapSol": False,
            "prioritizationFeeLamports": 0,
            "dynamicComputeUnitLimit": False,
            "quoteResponse": json.loads(read.capture.response_json, parse_float=Decimal),
        }
        and builder.request_json.endswith(read.capture.response_json + "}"),
        "builder_request",
        "Builder request must contain the exact selected quote and treasury",
    )
    response = json.loads(builder.response_json)
    require(
        not any(
            response.get(k)
            for k in (
                "tokenLedgerInstruction",
                "otherInstructions",
                "cleanupInstruction",
                "simulationError",
                "prioritizationFeeLamports",
            )
        ),
        "extra_instruction",
        "Unsupported ledger, cleanup, fee or extra instructions",
    )
    refs = (read.evidence.id, builder.sha256)

    def ix(row: dict[str, Any]) -> InstructionTrace:
        return InstructionTrace(**row, evidence_ids=refs)

    setup = tuple(ix(row) for row in response["setupInstructions"])
    budget = tuple(ix(row) for row in response["computeBudgetInstructions"])
    require(
        len(budget) <= 1
        and all(
            i.program_id == BUDGET
            and not i.accounts
            and len(i.instruction().data) == 5
            and i.instruction().data[0] == 2
            and 0 < int.from_bytes(i.instruction().data[1:], "little") <= 1400000
            for i in budget
        ),
        "compute_budget",
        "Only a bounded compute-unit limit is allowed",
    )
    src_mint, dst_mint = q.input.asset.mint, q.output.asset.mint
    assert src_mint and dst_mint
    src, dst = ata(payer, src_mint), ata(payer, dst_mint)
    for i in setup:
        require(
            i
            == trace(
                ATA,
                [
                    (payer, True, True),
                    (dst, False, True),
                    (payer, False, False),
                    (dst_mint, False, False),
                    (SYSTEM, False, False),
                    (SPL, False, False),
                ],
                bytes([1]),
                refs,
            ),
            "swap_setup",
            "Unsupported Jupiter setup instruction",
        )
    swap = ix(response["swapInstruction"])
    data = swap.instruction().data
    keys = [a.pubkey for a in swap.accounts]
    require(
        swap.program_id == JUP and len(data) >= 31,
        "swap_program",
        "Expected a Jupiter v6 ExactIn route",
    )
    shared = data[:8] == hashlib.sha256(b"global:shared_accounts_route").digest()[:8]
    require(
        shared or data[:8] == hashlib.sha256(b"global:route").digest()[:8],
        "swap_layout",
        "Unsupported Jupiter instruction discriminator",
    )
    indexes = (2, 3, 6, 8) if shared else (1, 2, 3, 5)
    require(
        len(keys) > max(indexes)
        and tuple(keys[i] for i in indexes) == (payer, src, dst, dst_mint)
        and keys[0] == SPL,
        "swap_accounts",
        "Route authority, mint or treasury token accounts mismatch",
    )
    require(
        swap.accounts[indexes[1]].is_writable
        and swap.accounts[indexes[2]].is_writable
        and keys[9 if shared else 6] == JUP
        and (shared or keys[4] in (dst, JUP)),
        "swap_accounts",
        "Unexpected fee account, destination override or account privileges",
    )
    require(not shared or keys[7] == src_mint, "swap_mint", "Route source mint mismatch")
    require(
        [a.pubkey for a in swap.accounts if a.is_signer] == [payer],
        "required_signers",
        "Unexpected Jupiter signer set",
    )
    require(
        struct.unpack("<QQHB", data[-19:]) == (q.input.raw, q.output.raw, q.slippage_bps, 0)
        and q.min_output.raw == (q.output.raw * (10_000 - q.slippage_bps) + 9_999) // 10_000,
        "swap_terms",
        "Encoded amount, quoted output, slippage or fee differs from capture",
    )
    offset = 9 if shared else 8
    require(
        int.from_bytes(data[offset : offset + 4], "little") == len(q.route)
        and all(step.swap.amm_key in keys for step in q.route),
        "swap_route",
        "Captured route pools or hop count differ from instruction",
    )
    protected = {h.token_account for h in x.inputs.treasury.holdings} - {src, dst, None}
    require(
        not any(a.is_writable and a.pubkey in protected for a in swap.accounts),
        "unexpected_treasury_account",
        "Route can write another treasury holding",
    )
    return (*budget, *setup, swap)


def build_drafts(
    x: FundingInputs,
    plan: FundingPlan,
    read: SelectedQuotes,
    builder: Receipt | None,
    tables: Receipt | None,
    block: Receipt,
    additional_builders: tuple[Receipt, ...] = (),
) -> tuple[Draft, ...]:
    payer = x.inputs.treasury.owner
    o = x.inputs.obligations[0]
    require(block.operation == "getLatestBlockhash", "blockhash", "Wrong recent blockhash evidence")
    recent = Hash.from_string(json.loads(block.response_json)["value"]["blockhash"])
    luts = []
    by_table: dict[str, list[str]] = {}
    prefix: tuple[InstructionTrace, ...] = ()
    reads = quote_list(read)
    builders = ((builder,) if builder else ()) + additional_builders
    require(
        len(reads) == len(builders),
        "builder_missing",
        "Every selected quote requires exactly one builder receipt",
    )
    instructions_by_swap = [
        swap_instructions(x, q, b) for q, b in zip(reads, builders, strict=True)
    ]
    keys = list(
        dict.fromkeys(
            k for b in builders for k in json.loads(b.response_json)["addressLookupTableAddresses"]
        )
    )
    if builders:
        # Only one compute-unit-limit instruction may appear in a message.
        limits = [ix for group in instructions_by_swap for ix in group if ix.program_id == BUDGET]
        prefix = tuple(limits[:1]) + tuple(
            ix for group in instructions_by_swap for ix in group if ix.program_id != BUDGET
        )
        if keys:
            require(tables is not None, "lookup_table", "Missing lookup table evidence")
            assert tables
            table_rows = json.loads(tables.response_json)["value"]
            require(
                tables.operation == "getMultipleAccounts"
                and json.loads(tables.request_json)[0] == keys
                and len(table_rows) == len(keys),
                "lookup_table",
                "Lookup response does not match requested addresses",
            )
            for address, row in zip(keys, table_rows, strict=True):
                require(
                    bool(row) and row["owner"] == TABLE,
                    "lookup_table",
                    "Invalid lookup table owner",
                )
                decoded = AddressLookupTable.deserialize(
                    base64.b64decode(row["data"][0], validate=True)
                )
                require(
                    decoded.meta.deactivation_slot == 2**64 - 1,
                    "lookup_table",
                    "Deactivated address lookup table",
                )
                luts.append(AddressLookupTableAccount(pk(address), decoded.addresses))
                by_table[address] = [str(a) for a in decoded.addresses]
    payment = payment_instructions(x, plan)
    # The prefix is diagnostic. Only the combined message proves dependent settlement.
    groups = [(DraftPurpose.OBLIGATION_PAYMENT, (*prefix, *payment), o.id)]
    if len(reads) == 1:
        groups.insert(0, (DraftPurpose.FUNDING_SWAP, prefix, reads[0].evidence.id))

    def compile_message(instructions: tuple[InstructionTrace, ...]) -> MessageV0:
        return MessageV0.try_compile(
            pk(payer), [i.instruction() for i in instructions], luts, recent
        )

    if len(reads) > 1:
        try:
            fits = 65 + len(to_bytes_versioned(compile_message(groups[0][1]))) <= 1232
        except CompileError:
            fits = False
        if not fits:
            groups = [
                (DraftPurpose.FUNDING_SWAP, group, q.evidence.id)
                for group, q in zip(instructions_by_swap, reads, strict=True)
            ]
    drafts = []
    for purpose, instructions, ref in groups:
        msg = compile_message(instructions)
        require(
            msg.header.num_required_signatures == 1 and str(msg.account_keys[0]) == payer,
            "required_signers",
            "Only the treasury may be a required signer",
        )
        payload = to_bytes_versioned(msg)
        wire = bytes([1]) + bytes(64) + payload
        require(
            len(wire) <= 1232,
            "transaction_size",
            "Atomic transaction exceeds Solana packet size; sequential effects unverified",
        )
        all_keys = [str(key) for key in msg.account_keys]
        for field in ("writable_indexes", "readonly_indexes"):
            for lookup in msg.address_table_lookups:
                all_keys.extend(
                    by_table[str(lookup.account_key)][i] for i in getattr(lookup, field)
                )
        drafts.append(
            Draft(
                id=hashlib.sha256(payload).hexdigest(),
                purpose=purpose,
                funding_leg_or_obligation_id=ref,
                fee_payer=payer,
                required_signers=(payer,),
                message_base64=base64.b64encode(payload).decode(),
                wire_base64=base64.b64encode(wire).decode(),
                instructions=instructions,
                account_keys=tuple(all_keys),
                authority="external_signature_required"
                if pk(payer).is_on_curve()
                else ("governance_pda" if payer == TREASURY else "off_curve_authority_unverified"),
                evidence_ids=tuple(
                    sorted(
                        {
                            block.sha256,
                            *(i for ix in instructions for i in ix.evidence_ids),
                            *([tables.sha256] if tables else []),
                        }
                    )
                ),
            )
        )
    return tuple(drafts)


def prepare(api: Providers, x: FundingInputs, plan: FundingPlan) -> Prepared:
    """Build unsigned messages from verified funding evidence and current provider reads."""
    try:
        return _prepare(api, x, plan)
    except PreparationError:
        raise
    except (KeyError, IndexError, TypeError, ValueError, struct.error, CompileError) as exc:
        raise PreparationError(
            "invalid_build_evidence",
            "Invalid builder instruction, lookup table or compiled message",
        ) from exc


def _prepare(api: Providers, x: FundingInputs, plan: FundingPlan) -> Prepared:
    read = validate_plan(x, plan, datetime.now(UTC))
    reads = quote_list(read)
    slot = evidence_slot(x, reads)
    config = {"commitment": "confirmed", "minContextSlot": slot}
    builders = []
    keys = []
    tables = None
    for q in reads:
        request, response = api.swap_instructions(q, x.inputs.treasury.owner)
        receipt = Receipt.capture("Jupiter /swap/v1/swap-instructions", request, response)
        swap_instructions(x, q, receipt)
        builders.append(receipt)
        keys.extend(json.loads(response)["addressLookupTableAddresses"])
    keys = list(dict.fromkeys(keys))
    require(len(keys) <= 16, "lookup_table", "Too many address lookup tables")
    if keys:
        tables = rpc_receipt(api, "getMultipleAccounts", [keys, {**config, "encoding": "base64"}])
    builder = builders[0] if builders else None
    extra = tuple(builders[1:])
    block = rpc_receipt(api, "getLatestBlockhash", [config])
    drafts = build_drafts(x, plan, read, builder, tables, block, extra)
    validate_plan(x, plan, datetime.now(UTC))
    return Prepared(
        plan=plan,
        block=block,
        builder=builder,
        additional_builders=extra,
        tables=tables,
        drafts=drafts,
    )

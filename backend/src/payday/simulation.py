"""Simulate immutable drafts and reconcile balances within the simulation bank."""

import base64
import json
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator
from solders.message import MessageV0

from payday.contracts import Asset, DraftPurpose, FundingPlan, QuoteRead, SimulationResult
from payday.contracts.common import Frozen
from payday.funding_market import FundingInputs
from payday.integrations.assets import SOL, SPL, SYSTEM
from payday.integrations.provider import Providers
from payday.money import from_base_units, money_context, mul, to_base_units
from payday.transaction_tools import (
    JUP,
    Draft,
    PreparationError,
    Prepared,
    Receipt,
    SelectedQuotes,
    ata,
    build_drafts,
    canonical,
    evidence_slot,
    pk,
    quote_list,
    require,
    rpc_receipt,
    validate_plan,
)


class BalanceChange(Frozen):
    account: str
    asset: str
    pre_raw: int
    post_raw: int


class SwapEffect(Frozen):
    quote_id: str
    source_mint: str
    input_raw: int
    settlement_mint: str
    output_raw: int
    minimum_raw: int


class VerifiedEffects(Frozen):
    balances: tuple[BalanceChange, ...]
    network_fee_lamports: int
    account_rent_lamports: int
    created_accounts: tuple[str, ...]
    swaps: tuple[SwapEffect, ...] = ()
    swap_input_raw: int | None
    swap_output_raw: int
    minimum_output_raw: int
    payment_raw: int
    evidence_ids: tuple[str, ...]


class SimulationCheck(Frozen):
    draft_id: str
    rpc: Receipt
    account_read: Receipt
    rent_read: Receipt | None
    simulation: SimulationResult
    effects: VerifiedEffects | None
    blocked_code: str | None = None
    blocked_reason: str | None = None

    @model_validator(mode="after")
    def _classification(self) -> "SimulationCheck":
        if self.effects is None:
            if not self.blocked_code or not self.blocked_reason:
                raise ValueError("An unverified simulation requires a rejection reason")
        elif not self.simulation.succeeded or self.blocked_code or self.blocked_reason:
            raise ValueError("Verified effects require a successful simulation without blockers")
        return self


INDEPENDENT_ONLY = "Only independent swap simulations fit. Cumulative funding and dependent payment are unverified."


class SimulationReport(Frozen):
    evidence_scope: Literal["atomic_workflow", "independent_swap_diagnostics"] = "atomic_workflow"
    checks: tuple[SimulationCheck, ...] = Field(min_length=1)
    governance_authorized: Literal[False] = False
    executed: Literal[False] = False

    @property
    def verified(self) -> bool:
        final = self.checks[-1].effects
        return (
            self.evidence_scope == "atomic_workflow"
            and final is not None
            and final.payment_raw > 0
            and all(
                c.effects is not None and c.simulation.succeeded and not c.blocked_code
                for c in self.checks
            )
        )


def recipients(x: FundingInputs) -> dict[str, int]:
    amounts: dict[str, int] = {}
    for o in x.inputs.obligations:
        assert o.payee.address
        amounts[o.payee.address] = amounts.get(o.payee.address, 0) + to_base_units(
            o.amount, o.settlement_asset.decimals
        )
    return amounts


def applicable_quotes(d: Draft, read: SelectedQuotes) -> tuple[QuoteRead, ...]:
    reads = quote_list(read)
    if d.purpose == DraftPurpose.FUNDING_SWAP:
        reads = tuple(q for q in reads if q.evidence.id == d.funding_leg_or_obligation_id)
        require(
            len(reads) == 1,
            "quote_identity",
            "Independent draft must identify exactly one selected quote",
        )
    return reads


def monitored(x: FundingInputs, d: Draft, read: SelectedQuotes) -> tuple[str, ...]:
    owner = x.inputs.treasury.owner
    mint = x.inputs.obligations[0].settlement_asset.mint
    keys = [owner]
    for q in applicable_quotes(d, read):
        source = q.quote.input.asset.mint
        assert source
        keys.append(ata(owner, source))
    if mint:
        keys.append(ata(owner, mint))
    if d.purpose == DraftPurpose.OBLIGATION_PAYMENT:
        keys.extend(ata(owner, mint) if mint else owner for owner in recipients(x))
    require(
        len(keys) == len(set(keys)), "account_alias", "Monitored account roles must be distinct"
    )
    return tuple(keys)


def uint(v: Any) -> int:
    require(
        type(v) is int or (isinstance(v, str) and v.isascii() and v.isdecimal()),
        "incomplete_balances",
        "Missing or invalid unsigned balance field",
    )
    n = int(v)
    require(0 <= n < 2**64, "incomplete_balances", "Out-of-range balance field")
    return n


def _token_row(
    rows: list[dict[str, Any]],
    index: int,
    owner: str,
    mint: str,
    decimals: int,
    absent: bool = False,
) -> int:
    matches = [r for r in rows if r["accountIndex"] == index]
    if not matches and absent:
        return 0
    require(
        len(matches) == 1,
        "token_balance",
        "Expected one simulation token balance for monitored account",
    )
    r = matches[0]
    require(
        (r["owner"], r["mint"], r["programId"], r["uiTokenAmount"]["decimals"])
        == (owner, mint, SPL, decimals),
        "token_identity",
        "Simulated token owner, mint, program or decimals mismatch",
    )
    return uint(r["uiTokenAmount"]["amount"])


def reconcile(
    x: FundingInputs,
    plan: FundingPlan,
    d: Draft,
    read: SelectedQuotes,
    rpc: Receipt,
    before: Receipt,
    rent: Receipt | None,
) -> VerifiedEffects:
    reads = applicable_quotes(d, read)
    response = json.loads(rpc.response_json)
    value = response["value"]
    slot = uint(response["context"]["slot"])
    require(
        rpc.operation == "simulateTransaction" and before.operation == "getMultipleAccounts",
        "receipt_method",
        "Wrong RPC evidence method",
    )
    if rent:
        require(
            rent.operation == "getMinimumBalanceForRentExemption"
            and json.loads(rent.request_json) == [165, {"commitment": "confirmed"}],
            "rent",
            "Incorrect rent-exemption request",
        )
    request = json.loads(rpc.request_json)
    names = monitored(x, d, read)
    require(
        request[0] == d.wire_base64
        and request[1]["sigVerify"] is False
        and request[1]["replaceRecentBlockhash"] is True
        and request[1]["commitment"] == "confirmed"
        and (len(reads) <= 1 or request[1].get("innerInstructions") is True)
        and request[1]["encoding"] == "base64"
        and request[1]["accounts"]["encoding"] == "base64"
        and tuple(request[1]["accounts"]["addresses"]) == names
        and slot >= request[1]["minContextSlot"],
        "simulation_request",
        "Simulation context or request does not match unsigned draft",
    )
    require(value["err"] is None, "runtime_error", canonical(value["err"]))
    pre, post = value["preBalances"], value["postBalances"]
    require(
        len(pre) == len(post) == len(d.account_keys)
        and len(set(d.account_keys)) == len(d.account_keys),
        "incomplete_balances",
        "Missing or ambiguous transaction account balances",
    )
    loaded = value["loadedAddresses"]["writable"] + value["loadedAddresses"]["readonly"]
    message = MessageV0.from_bytes(base64.b64decode(d.message_base64, validate=True)[1:])
    require(
        list(d.account_keys[len(message.account_keys) :]) == loaded,
        "lookup_table",
        "Runtime address lookup mapping differs from compiled keys",
    )
    records = json.loads(before.response_json)
    read_keys, options = json.loads(before.request_json)
    minimum_evidence_slot = evidence_slot(x, reads)
    require(
        read_keys == list(names)
        and options["commitment"] == "confirmed"
        and minimum_evidence_slot <= options["minContextSlot"] <= records["context"]["slot"] <= slot
        and before.observed_at <= rpc.observed_at
        and (rent is None or rent.observed_at <= rpc.observed_at)
        and len(records["value"]) == len(value["accounts"]) == len(names),
        "account_read",
        "Account read and simulation evidence do not match",
    )
    rows = dict(zip(names, records["value"], strict=True))
    after = dict(zip(names, value["accounts"], strict=True))

    def lamports(key: str) -> tuple[int, int]:
        index = d.account_keys.index(key)
        return uint(pre[index]), uint(post[index])

    payer = d.fee_payer
    o = x.inputs.obligations[0]
    recipient = o.payee.address
    assert recipient
    req = plan.requirements[0]
    payment = req.raw if d.purpose == DraftPurpose.OBLIGATION_PAYMENT else 0
    fee = uint(value["fee"])
    require(fee > 0, "fee_missing", "Simulation must report the charged network fee")
    pre_sol, post_sol = lamports(payer)
    changes = [BalanceChange(account=payer, asset="SOL", pre_raw=pre_sol, post_raw=post_sol)]
    created = []
    rent_cost = 0
    mint = req.asset.mint
    balances: dict[str, tuple[int, int]] = {}
    treasury_tokens: dict[str, tuple[int, int]] = {}
    targets: list[tuple[str, Asset]] = []
    targets.extend((payer, q.quote.input.asset) for q in reads)
    if mint:
        targets.append((payer, req.asset))
        if payment:
            targets.extend((address, req.asset) for address in recipients(x))
    require(
        rows[payer]
        and after[payer]
        and all(
            r["owner"] == SYSTEM and not r["executable"] and r["data"][0] == ""
            for r in (rows[payer], after[payer])
        ),
        "payer_account",
        "Expected a system-owned treasury fee payer",
    )
    require(
        rows[payer]["lamports"] == pre_sol and after[payer]["lamports"] == post_sol,
        "payer_balance",
        "Treasury account read disagrees with the simulation bank",
    )
    for owner, asset in targets:
        assert asset.mint
        address = ata(owner, asset.mint)
        index = d.account_keys.index(address)
        start, end = lamports(address)
        absent = start == 0 and rows[address] is None
        old = _token_row(
            value["preTokenBalances"], index, owner, asset.mint, asset.decimals, absent
        )
        new = _token_row(value["postTokenBalances"], index, owner, asset.mint, asset.decimals)
        result = after[address]
        require(
            result is not None
            and result["owner"] == SPL
            and result["lamports"] == end
            and not result["executable"],
            "token_state",
            "Expected a persistent classic SPL account",
        )
        data = base64.b64decode(result["data"][0], validate=True)
        require(
            len(data) == 165
            and data[:32] == bytes(pk(asset.mint))
            and data[32:64] == bytes(pk(owner))
            and int.from_bytes(data[64:72], "little") == new
            and data[108] == 1,
            "token_state",
            "Post-state token data differs from simulated balances",
        )
        if absent:
            require(
                rent is not None
                and end == uint(json.loads(rent.response_json))
                and data[72:76] == bytes(4)
                and data[129:133] == bytes(4),
                "rent",
                "Creation cost or token authority differs from expected ATA",
            )
            rent_cost += end
            created.append(address)
        else:
            previous = rows[address]
            require(
                previous is not None
                and previous["owner"] == SPL
                and previous["lamports"] == start == end,
                "token_state",
                "Token account rent or owner changed",
            )
            old_data = base64.b64decode(previous["data"][0], validate=True)
            require(
                old_data[:64] == data[:64]
                and old_data[72:] == data[72:]
                and int.from_bytes(old_data[64:72], "little") == old,
                "token_state",
                "Authority, token state or pre-read amount changed",
            )
        changes.append(
            BalanceChange(account=address, asset=asset.symbol, pre_raw=old, post_raw=new)
        )
        balances[address] = (old, new)
        if owner == payer:
            treasury_tokens[address] = (old, new)
    for side in ("preTokenBalances", "postTokenBalances"):
        for row in value[side]:
            if row.get("owner") == payer:
                key = d.account_keys[row["accountIndex"]]
                require(
                    key in treasury_tokens,
                    "unexpected_treasury_account",
                    "Unexpected treasury token account in simulated route",
                )
    src_delta = out_delta = minimum = 0
    sold = {}
    swaps = []
    swap_indexes = [i for i, ix in enumerate(d.instructions) if ix.program_id == JUP]
    for i, selected in enumerate(reads):
        q = selected.quote
        assert q.input.asset.mint and mint
        start, end = balances[ata(payer, q.input.asset.mint)]
        src_delta = start - end
        require(src_delta == q.input.raw, "swap_input", "Treasury debit differs from ExactIn quote")
        require(
            src_delta <= mul(start, plan.policy.max_share_of_holding_sold),
            "sale_cap",
            "Source exceeds sale-share cap",
        )
        sold[q.input.asset] = src_delta
        minimum += q.min_output.raw
        if len(reads) > 1:
            groups = [
                g for g in value.get("innerInstructions") or [] if g["index"] == swap_indexes[i]
            ]
            require(
                len(groups) == 1,
                "inner_transfers",
                "Missing distinct per-route bank transfer trace",
            )
            dst = ata(payer, mint)
            source_account = ata(payer, q.input.asset.mint)
            net_input = 0
            net = 0
            for ix in groups[0]["instructions"]:
                if ix.get("programId") != SPL:
                    continue
                parsed = ix.get("parsed", {})
                require(
                    bool(parsed),
                    "inner_transfers",
                    "Missing parsed SPL instruction for a multi-swap route",
                )
                if parsed["type"] not in ("transfer", "transferChecked"):
                    continue
                info = parsed["info"]
                units = uint(info.get("amount", info.get("tokenAmount", {}).get("amount")))
                net_input += units * (
                    int(info["source"] == source_account)
                    - int(info["destination"] == source_account)
                )
                net += units * (int(info["destination"] == dst) - int(info["source"] == dst))
            require(
                net_input == src_delta,
                "swap_input",
                "Individual router input differs from the bank debit",
            )
            require(
                net >= q.min_output.raw,
                "minimum_proceeds",
                "One route fell below its individual minimum",
            )
            swaps.append(
                SwapEffect(
                    quote_id=q.evidence_id,
                    source_mint=q.input.asset.mint,
                    input_raw=src_delta,
                    settlement_mint=mint,
                    output_raw=net,
                    minimum_raw=q.min_output.raw,
                )
            )
    if mint:
        start, end = balances[ata(payer, mint)]
        out_delta = end - start + payment
        require(
            out_delta >= minimum if read else out_delta == 0,
            "minimum_proceeds",
            "Simulated settlement proceeds are below quote floor or direct debit mismatches",
        )
        if swaps:
            require(
                sum(v.output_raw for v in swaps) == out_delta,
                "swap_output",
                "Individual proceeds differ from the treasury bank delta",
            )
        if payment:
            for address, raw_amount in recipients(x).items():
                start, end = balances[ata(address, mint)]
                require(
                    end - start == raw_amount,
                    "recipient_amount",
                    "Recipient token credit differs from obligations",
                )
    elif payment:
        for address, raw_amount in recipients(x).items():
            start, end = lamports(address)
            require(
                end - start == raw_amount,
                "recipient_amount",
                "Recipient SOL credit differs from obligations",
            )
            changes.append(BalanceChange(account=address, asset="SOL", pre_raw=start, post_raw=end))
    require(
        pre_sol - post_sol == fee + rent_cost + (payment if not mint else 0),
        "native_outflow",
        "Treasury SOL debit does not reconcile to fees, rent and payment",
    )
    require(
        fee + rent_cost <= plan.fee_budget_lamports,
        "fee_budget",
        f"Fee and account creation cost {fee + rent_cost} exceed {plan.fee_budget_lamports} lamports",
    )
    for r in plan.policy.reserves:
        if r.asset == SOL:
            require(post_sol >= r.raw, "reserve", "Treasury SOL reserve breached")
        elif r.asset.mint and ata(payer, r.asset.mint) in treasury_tokens:
            require(
                treasury_tokens[ata(payer, r.asset.mint)][1] >= r.raw,
                "reserve",
                "Insufficient proven token reserve",
            )
        elif r.raw:
            raise PreparationError(
                "reserve_unverified", f"No simulated closing balance for {r.asset.symbol} reserve"
            )
    for limit in plan.policy.spending_limits:
        outflow = (payment if limit.asset == req.asset else 0) + (
            fee + rent_cost if limit.asset == SOL else 0
        )
        outflow += sold.get(limit.asset, 0)
        require(
            outflow <= limit.raw,
            "spending_limit",
            f"{limit.asset.symbol} cumulative simulated outflow exceeds spending limit",
        )
    if plan.policy.min_post_payment_reserve_usd:
        with localcontext(money_context()):
            lower = Decimal(0)
            for m in x.markets:
                if m.check(rpc.observed_at, plan.policy):
                    continue
                units = (
                    post_sol
                    if m.asset == SOL
                    else treasury_tokens.get(ata(payer, m.asset.mint), (0, 0))[1]
                    if m.asset.mint
                    else 0
                )
                lower += from_base_units(units, m.asset.decimals) * m.low
        require(
            lower >= plan.policy.min_post_payment_reserve_usd,
            "usd_reserve",
            "Simulated holdings cannot prove the USD reserve",
        )
    return VerifiedEffects(
        balances=tuple(changes),
        network_fee_lamports=fee,
        account_rent_lamports=rent_cost,
        created_accounts=tuple(created),
        swap_input_raw=src_delta if len(reads) <= 1 else None,
        swaps=tuple(swaps),
        swap_output_raw=out_delta,
        minimum_output_raw=minimum,
        payment_raw=payment,
        evidence_ids=(d.id, rpc.sha256, before.sha256, *([rent.sha256] if rent else [])),
    )


def simulate(api: Providers, x: FundingInputs, prepared: Prepared) -> SimulationReport:
    try:
        p = Prepared.model_validate_json(prepared.model_dump_json())
    except ValidationError as exc:
        raise PreparationError(
            "draft_mismatch", "Draft bytes or evidence receipts failed integrity checks"
        ) from exc
    read = validate_plan(x, p.plan, datetime.now(UTC))
    require(
        build_drafts(x, p.plan, read, p.builder, p.tables, p.block, p.additional_builders)
        == p.drafts,
        "draft_mismatch",
        "Draft bytes or instruction provenance differ from verified preparation",
    )
    minimum_slot = max(
        json.loads(p.block.response_json)["context"]["slot"],
        evidence_slot(x, quote_list(read)),
    )
    checks = []
    for d in p.drafts:
        names = list(monitored(x, d, read))
        before = rpc_receipt(
            api,
            "getMultipleAccounts",
            [
                names,
                {"commitment": "confirmed", "encoding": "base64", "minContextSlot": minimum_slot},
            ],
        )
        rent = (
            rpc_receipt(
                api, "getMinimumBalanceForRentExemption", [165, {"commitment": "confirmed"}]
            )
            if x.inputs.obligations[0].settlement_asset.mint
            else None
        )
        slot = json.loads(before.response_json)["context"]["slot"]
        validate_plan(x, p.plan, datetime.now(UTC))
        params, raw = api.simulate_unsigned(d.wire_base64, slot, names)
        receipt = Receipt.capture("simulateTransaction", canonical(params), canonical(raw))
        value = raw["value"]
        error = canonical(value["err"]) if value["err"] is not None else None
        sim = SimulationResult(
            simulated_at=receipt.observed_at,
            slot=raw["context"]["slot"],
            error=error,
            units_consumed=value.get("unitsConsumed"),
            logs=tuple(value.get("logs") or ()),
        )
        effects = None
        code = reason = None
        try:
            validate_plan(x, p.plan, receipt.observed_at)
            effects = reconcile(x, p.plan, d, read, receipt, before, rent)
        except PreparationError as exc:
            code, reason = exc.code, str(exc)
        except (KeyError, TypeError, ValueError, IndexError):
            code, reason = (
                "incomplete_simulation",
                "Missing or malformed simulation account evidence",
            )
        checks.append(
            SimulationCheck(
                draft_id=d.id,
                rpc=receipt,
                account_read=before,
                rent_read=rent,
                simulation=sim,
                effects=effects,
                blocked_code=code,
                blocked_reason=reason,
            )
        )
        if effects is None:
            break
        minimum_slot = sim.slot
    return SimulationReport(
        checks=tuple(checks),
        evidence_scope="atomic_workflow"
        if p.drafts[-1].purpose == DraftPurpose.OBLIGATION_PAYMENT
        else "independent_swap_diagnostics",
    )

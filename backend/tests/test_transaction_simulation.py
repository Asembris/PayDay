import base64
import json
from datetime import datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError
from solders.transaction import VersionedTransaction

from payday.cases import load_cases
from payday.config import Settings
from payday.contracts import CaseMode, LegAction
from payday.funding import evaluate
from payday.integrations.assets import SOL
from payday.integrations.provider import Providers
from payday.simulation import reconcile, simulate
from payday.simulation_demo import RECORD, Demonstration, verify_record
from payday.transaction_tools import (
    PreparationError,
    Receipt,
    build_drafts,
    canonical,
    prepare,
    swap_instructions,
    validate_plan,
)

DEMO = Demonstration.model_validate_json(RECORD.read_bytes())
X = DEMO.funding
P = DEMO.funded.prepared
D = P.drafts[-1]
CHECK = DEMO.funded.result.checks[-1]
Q = next(
    r
    for r in X.quotes
    if r.evidence.id
    == next(leg.quote_evidence_id for leg in P.plan.legs if leg.action == LegAction.SWAP)
)


def replace_response(receipt, raw):
    return Receipt.capture(receipt.operation, receipt.request_json, canonical(raw))


def test_record_rebuilds_all_unsigned_instructions_and_verifies_both_verdicts():
    verify_record(DEMO)
    assert DEMO.funded.result.verified and not DEMO.fee_limited.result.verified
    for draft in P.drafts:
        tx = VersionedTransaction.from_bytes(base64.b64decode(draft.wire_base64))
        tx.sanitize()
        assert len(tx.signatures) == 1 and bytes(tx.signatures[0]) == bytes(64)
        assert draft.authority == "governance_pda" and draft.required_signers == (
            X.inputs.treasury.owner,
        )
        assert not draft.authorized and all(ix.evidence_ids for ix in draft.instructions)
    assert not DEMO.funded.result.executed and not DEMO.funded.result.governance_authorized
    assert CHECK.effects.payment_raw == 100_000_000
    assert CHECK.effects.swap_output_raw >= Q.quote.min_output.raw
    assert CHECK.effects.account_rent_lamports > 0
    blocked = DEMO.fee_limited.result.checks[-1]
    assert (
        blocked.simulation.succeeded
        and blocked.effects is None
        and blocked.blocked_code == "fee_budget"
    )


def test_typed_tools_round_trip_through_recorded_provider(monkeypatch):
    fixed = P.block.observed_at

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr("payday.transaction_tools.datetime", Clock)
    monkeypatch.setattr("payday.simulation.datetime", Clock)
    calls = []
    checks = iter(DEMO.funded.result.checks)
    current = None

    def handler(request):
        nonlocal current
        body = json.loads(request.content)
        if request.url.host.endswith("jup.ag"):
            assert request.content.decode() == P.builder.request_json
            return httpx.Response(200, content=P.builder.response_json)
        method = body["method"]
        calls.append(method)
        params = body["params"]
        if method == "getLatestBlockhash":
            raw = P.block.response_json
        elif method == "getMultipleAccounts" and params[0] == json.loads(P.tables.request_json)[0]:
            raw = P.tables.response_json
        elif method == "getMultipleAccounts":
            current = next(checks)
            raw = current.account_read.response_json
        elif method == "getMinimumBalanceForRentExemption":
            raw = current.rent_read.response_json
        else:
            assert method == "simulateTransaction"
            assert params == json.loads(current.rpc.request_json)
            raw = current.rpc.response_json
        return httpx.Response(200, json={"result": json.loads(raw)})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        api = Providers(client, Settings(helius_api_key="unit-test"))
        built = prepare(api, X, P.plan)
        assert [d.id for d in built.drafts] == [d.id for d in P.drafts]
        report = simulate(api, X, built)
    assert report.verified and calls.count("simulateTransaction") == 2


def test_freshness_integrity_readiness_and_redemption_gate_precede_provider_calls():
    with pytest.raises(PreparationError, match="stale"):
        validate_plan(
            X, P.plan, P.block.observed_at + timedelta(seconds=X.policy.max_quote_age_seconds + 1)
        )
    with pytest.raises(PreparationError, match="differs"):
        validate_plan(X, P.plan.model_copy(update={"fee_budget_lamports": 0}), P.block.observed_at)
    with pytest.raises(ValidationError, match="integrity"):
        Receipt.model_validate(
            P.builder.model_dump() | {"response_json": P.builder.response_json + " "}
        )
    jip8 = next(c for c in load_cases().values() if c.id.startswith("jip8"))
    with pytest.raises(PreparationError, match="redemption"):
        validate_plan(X.model_copy(update={"inputs": jip8.inputs}), P.plan, P.block.observed_at)
    o = X.inputs.obligations[0].model_copy(update={"amount": Decimal("99999999999")})
    inputs = X.inputs.model_copy(update={"obligations": (o,)})
    impossible = X.model_copy(update={"inputs": inputs})
    plan = evaluate(inputs, CaseMode.LIVE, X.policy, markets=X.markets, quotes=X.quotes)
    with pytest.raises(PreparationError) as exc:
        validate_plan(impossible, plan, P.block.observed_at)
    assert exc.value.code == "funding_blocked"


@pytest.mark.parametrize("change", ["amount", "signer", "program", "extra", "request"])
def test_jupiter_instruction_build_must_match_the_quote(change):
    obj = json.loads(P.builder.response_json)
    swap = obj["swapInstruction"]
    if change == "amount":
        data = bytearray(base64.b64decode(swap["data"]))
        data[-19] ^= 1
        swap["data"] = base64.b64encode(data).decode()
    elif change == "signer":
        swap["accounts"][0]["isSigner"] = True
    elif change == "program":
        swap["programId"] = X.inputs.treasury.owner
    elif change == "extra":
        obj["otherInstructions"] = [swap]
    receipt = replace_response(P.builder, obj)
    if change == "request":
        receipt = Receipt.capture(
            receipt.operation,
            receipt.request_json.replace(
                '"prioritizationFeeLamports": 0', '"prioritizationFeeLamports": 99'
            ),
            receipt.response_json,
        )
    with pytest.raises(PreparationError):
        swap_instructions(X, Q, receipt)


def test_draft_substitution_is_blocked_before_simulation(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return P.block.observed_at

    monkeypatch.setattr("payday.simulation.datetime", Clock)
    modified = P.model_copy(
        update={
            "drafts": (P.drafts[0], D.model_copy(update={"wire_base64": P.drafts[0].wire_base64}))
        }
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("unexpected network call"))
    ) as client:
        with pytest.raises(PreparationError, match="Draft bytes"):
            simulate(Providers(client, Settings()), X, modified)


@pytest.mark.parametrize(
    ("field", "code"),
    [
        ("err", "runtime_error"),
        ("account", "token_state"),
        ("fee", "native_outflow"),
        ("lookup", "lookup_table"),
        ("rent", "rent"),
    ],
)
def test_simulation_success_requires_reconciled_financial_evidence(field, code):
    raw = json.loads(CHECK.rpc.response_json)
    value = raw["value"]
    rent = CHECK.rent_read
    if field == "err":
        value["err"] = {"InstructionError": [1, "Custom"]}
    elif field == "fee":
        value["fee"] += 1
    elif field == "account":
        value["accounts"][-1]["owner"] = X.inputs.treasury.owner
    elif field == "lookup":
        value["loadedAddresses"]["readonly"] = []
    else:
        rent = replace_response(rent, 1)
    with pytest.raises(PreparationError) as exc:
        reconcile(X, P.plan, D, Q, replace_response(CHECK.rpc, raw), CHECK.account_read, rent)
    assert exc.value.code == code


def test_simulated_quote_floor_uses_atomic_treasury_and_recipient_deltas():
    raw = json.loads(CHECK.rpc.response_json)
    value = raw["value"]
    target = X.inputs.obligations[0].settlement_asset
    from payday.transaction_tools import ata

    key = ata(D.fee_payer, target.mint)
    row = next(
        r for r in value["postTokenBalances"] if r["accountIndex"] == D.account_keys.index(key)
    )
    # Move the settling ATA below the quoted floor while retaining consistent account bytes.
    row["uiTokenAmount"]["amount"] = "0"
    post = value["accounts"][
        json.loads(CHECK.rpc.request_json)[1]["accounts"]["addresses"].index(key)
    ]
    data = bytearray(base64.b64decode(post["data"][0]))
    data[64:72] = bytes(8)
    post["data"][0] = base64.b64encode(data).decode()
    with pytest.raises(PreparationError) as exc:
        reconcile(
            X, P.plan, D, Q, replace_response(CHECK.rpc, raw), CHECK.account_read, CHECK.rent_read
        )
    assert exc.value.code == "minimum_proceeds"


def test_unsigned_native_payment_uses_exact_system_transfer():
    o = X.inputs.obligations[0].model_copy(
        update={"settlement_asset": SOL, "amount": Decimal("0.125")}
    )
    inputs = X.inputs.model_copy(update={"obligations": (o,)})
    example = X.model_copy(update={"inputs": inputs, "quotes": ()})
    plan = evaluate(inputs, CaseMode.LIVE, example.policy, markets=example.markets)
    assert validate_plan(example, plan, P.block.observed_at) is None
    (payment,) = build_drafts(example, plan, None, None, None, P.block)
    assert len(payment.instructions) == 1
    ix = payment.instructions[0]
    assert int.from_bytes(ix.instruction().data[4:], "little") == 125_000_000
    assert ix.accounts[-1].pubkey == o.payee.address


def test_transport_refuses_signed_bytes_and_unrestricted_simulation():
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("unexpected network call"))
    ) as client:
        api = Providers(client, Settings())
        wire = bytearray(base64.b64decode(D.wire_base64))
        wire[1] = 1
        with pytest.raises(ValueError, match="unsigned"):
            api.simulate_unsigned(base64.b64encode(wire).decode(), 1, [])
        with pytest.raises(ValueError, match="fixed"):
            api.rpc("simulateTransaction", [])


def test_stale_bank_and_truncated_success_cannot_verify():
    raw = json.loads(CHECK.account_read.response_json)
    raw["context"]["slot"] = 1
    before = replace_response(CHECK.account_read, raw)
    with pytest.raises(PreparationError) as exc:
        reconcile(X, P.plan, D, Q, CHECK.rpc, before, CHECK.rent_read)
    assert exc.value.code == "account_read"
    prefix_only = DEMO.funded.result.model_copy(update={"checks": DEMO.funded.result.checks[:1]})
    assert not prefix_only.verified
    with pytest.raises(ValueError, match="Missing atomic"):
        verify_record(
            DEMO.model_copy(
                update={"funded": DEMO.funded.model_copy(update={"result": prefix_only})}
            )
        )


def test_signed_wire_cannot_be_represented_in_an_m4_draft():
    wire = bytearray(base64.b64decode(D.wire_base64))
    wire[1] = 1
    with pytest.raises(ValidationError, match="null signature"):
        type(D).model_validate(D.model_dump() | {"wire_base64": base64.b64encode(wire).decode()})

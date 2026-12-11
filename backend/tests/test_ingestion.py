"""Provider-boundary tests using mainnet recordings. Mutations exercise failure paths only."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from payday.cases import load_cases
from payday.config import Settings
from payday.contracts import CaseInputs, DemoCase
from payday.evidence_api import providers
from payday.integrations.assets import ASSETS, MINTS, SOL
from payday.integrations.governance import current_proposal, inserted_payload, reconcile
from payday.integrations.market import historical_market, quote, spot
from payday.integrations.provider import ProviderError, Providers
from payday.integrations.tiprouter import (
    CASE_ID,
    CUTOFF_SLOT,
    TREASURY,
    replay_inputs,
    replay_outcome,
)
from payday.integrations.treasury import historical_inventory, inventory
from payday.main import app

DIR = Path(__file__).parent / "fixtures/m2"
P20 = "9jxZW8LxApcqxkFvd8bGUbPyCD8faUptCc3oFqWrFtrh"
PAY20 = "ERh8VtugtQcZh8HhqMJe1WabAV9o7tmQw7GAX1VRUhUG"
PYUSD_OWNER = "8G76Nr2jrBsVJGaJdfDKRYbLrfqAQ1TUe87JforqnMtE"
CUTOFF = datetime(2024, 12, 1, 22, 40, 40, tzinfo=UTC)


def settings():
    return Settings(
        _env_file=None, helius_api_key=SecretStr("test"), coingecko_api_key=SecretStr("test")
    )


def recorded(name, mutate=None):
    records = json.loads((DIR / f"{name}.json").read_text())

    def dispatch(request):
        key = (
            json.loads(request.content)
            if request.method == "POST"
            else request.url.raw_path.decode()
        )
        row = next(
            (r for r in records if r["host"] == request.url.host and r["request"] == key), None
        )
        assert row is not None, (name, key)
        if mutate:
            data = json.loads(row["response"])
            mutate(key, data)
            return httpx.Response(200, json=data)
        return httpx.Response(200, content=row["response"])

    return Providers(httpx.Client(transport=httpx.MockTransport(dispatch)), settings())


def test_multislot_inventory_with_aggregated_accounts_and_exclusions():
    r = inventory(recorded("treasury"), TREASURY)
    assert r.snapshot.completeness == "partial" and r.snapshot.slot is None
    assert len({e.slot for e in r.evidence}) > 1
    assert len(r.exclusions) == 53
    assert all(e.evidence_id in {v.id for v in r.evidence} for e in r.exclusions)
    assert sum(h.amount.asset.symbol == "JitoSOL" for h in r.snapshot.holdings) == 2
    assert {a.asset.symbol: a.ui for a in r.totals}["JitoSOL"] == Decimal("95176.123886940")


def test_actual_token2022_balance():
    result = inventory(recorded("token2022"), PYUSD_OWNER)
    assert next(a for a in result.totals if a.asset.symbol == "PYUSD").ui == Decimal(
        "11895357.459966"
    )


def test_confidential_token_account_marks_public_inventory_partial():
    def mutate(key, row):
        row["result"]["context"]["slot"] = 100
        if key["method"] == "getTokenAccountsByOwner":
            for a in row["result"]["value"]:
                info = a["account"]["data"]["parsed"]["info"]
                if info["mint"] == ASSETS["PYUSD"].mint:
                    info["extensions"] = [{"extension": "confidentialTransferAccount"}]

    result = inventory(recorded("token2022", mutate), PYUSD_OWNER)
    assert result.snapshot.completeness == "partial"
    assert any(e.raw is None and "Confidential" in e.reason for e in result.exclusions)


@pytest.mark.parametrize("state,expected", [("initialized", "complete"), ("frozen", "filtered")])
def test_single_slot_inventory_completeness(state, expected):
    def mutate(key, row):
        row["result"]["context"]["slot"] = 100
        if key["method"] == "getTokenAccountsByOwner":
            row["result"]["value"] = [
                a
                for a in row["result"]["value"]
                if a["account"]["data"]["parsed"]["info"]["mint"] in MINTS
            ]
            for account in row["result"]["value"]:
                account["account"]["data"]["parsed"]["info"]["state"] = state

    result = inventory(recorded("token2022", mutate), PYUSD_OWNER)
    assert result.snapshot.slot == 100 and result.snapshot.completeness == expected
    if state == "frozen":
        assert {e.reason for e in result.exclusions} == {"Account state frozen"}


def test_coin_prices_and_rolling_volumes_are_exact():
    result = spot(recorded("spot"), ASSETS["JTO"])
    assert [p.usd_price for p in result.prices] == [
        Decimal("0.151879"),
        Decimal("0.15186999897829149930317504662575219292722128"),
        Decimal("0.15131242185150182"),
    ]
    assert result.volume_24h_usd == Decimal("23986553.427060686")
    assert result.jupiter_difference_bps.quantize(Decimal(".01")) == Decimal("-37.30")
    assert result.jupiter_vs_onchain_bps.quantize(Decimal(".01")) == Decimal("-36.71")
    assert {p.evidence_id for p in result.prices} == {ref.id for ref in result.evidence}


def test_time_weighted_history_is_cutoff_bounded():
    with localcontext() as context:
        context.prec = 5
        history = historical_market(recorded("history"), ASSETS["JitoSOL"], CUTOFF)
    assert history.twap_7d_usd == Decimal("276.76864858732430707936507936507936508")
    assert len(history.prices) == 169 and len(history.volumes_24h) == 168
    assert (
        max(p.unix_ms for p in history.prices + history.volumes_24h)
        <= int(CUTOFF.timestamp()) * 1000
    )
    assert history.evidence.use == "archive"


@pytest.mark.parametrize("bad", ["gap", "opening", "future"])
def test_historical_price_coverage(bad):
    def mutate(key, data):
        if bad == "gap":
            del data["prices"][5:8]
        elif bad == "opening":
            data["prices"] = data["prices"][4:]
        else:
            data["prices"].append([9999999999999, 999999999])

    api = recorded("history", mutate)
    if bad == "future":
        assert all(
            p.usd != 999999999 for p in historical_market(api, ASSETS["JitoSOL"], CUTOFF).prices
        )
    else:
        with pytest.raises(ProviderError):
            historical_market(api, ASSETS["JitoSOL"], CUTOFF)


def test_exactin_guaranteed_floor_and_context_time():
    result = quote(recorded("quote"), SOL, ASSETS["USDC"], 10**9, 50)
    q = result.quote
    assert (q.output.raw, q.min_output.raw, q.slippage_bps, q.context_slot) == (
        57305685,
        57019157,
        50,
        480218112,
    )
    assert q.observed_at == result.evidence.observed_at
    assert q.is_fresh(q.observed_at + timedelta(seconds=60), 60)
    assert not q.is_fresh(q.observed_at + timedelta(seconds=61), 60)
    assert not q.is_fresh(q.observed_at - timedelta(seconds=1), 60)


def test_quote_must_match_request():
    def mutate(key, row):
        if isinstance(key, str):
            row["swapMode"] = "ExactOut"

    with pytest.raises(ProviderError, match="match"):
        quote(recorded("quote", mutate), SOL, ASSETS["USDC"], 10**9, 50)


def comparable(section):
    data = section.model_dump(mode="json")
    for e in data["evidence"]:
        e.pop("retrieved_at")
    return data


def test_jip8_rebuild_uses_only_input_recordings():
    committed = load_cases()[CASE_ID]
    assert comparable(replay_inputs(recorded("jip8_inputs"))) == comparable(committed.inputs)
    assert comparable(replay_outcome(recorded("jip8_evaluation"))) == comparable(
        committed.ground_truth
    )
    o = committed.inputs.obligations[0]
    assert (
        o.status == "proposed"
        and o.denomination_asset == ASSETS["JitoSOL"]
        and o.settlement_asset == SOL
    )
    assert [h.amount.ui for h in committed.inputs.treasury.holdings] == [
        Decimal("5.580575029"),
        Decimal("42647.301152208"),
    ]


def test_jip5_unchecked_payload_joined_to_archived_source_balance():
    api = recorded("jip5")
    p = inserted_payload(
        api,
        "4EGs4zsLDYNSyDyKVTTBQN4gHbNvBFPLQEQ2mBMdmkG9",
        "GRM92MuuqMSm9aAWFx929kq7NRTs1QvdngfEqZQXy7VU",
        284701950,
    )
    ix = p.instructions[0]
    assert ix.kind == "token_transfer" and ix.mint is None
    r = historical_inventory(api, TREASURY, 284701950, (ix.source,), native=False)
    saved = load_cases()["jip5-bug-bounty-2024"].inputs
    assert (
        r.snapshot.as_of == saved.as_of
        and r.snapshot.holdings[0].amount == saved.treasury.holdings[0].amount
    )
    assert ix.raw == 10**15 and ix.destination == saved.obligations[0].payee.address


def test_jip20_rebuild_matches_committed_inputs():
    result = historical_inventory(recorded("jip20_balance"), TREASURY, 359739383)
    saved = load_cases()["jip20-tiprouter-reimbursement-2025"].inputs
    assert (
        result.snapshot.as_of == saved.as_of
        and result.snapshot.holdings[0].amount == saved.treasury.holdings[0].amount
    )
    r = reconcile(recorded("jip20_reconciliation"), 1527, 2, P20, PAY20, 359739383)
    assert set(r.text_assets) == {"SOL", "JitoSOL"} and r.payload_assets == ("SOL",)
    assert r.review_required and r.payload.instructions[0].raw == 2827801435757
    assert all(e.use == "archive" and e.observed_at <= saved.as_of for e in r.evidence)


def test_live_proposal_and_payload_accounts_agree():
    r = current_proposal(recorded("current_proposal"), P20)
    assert r.proposal.state == "Completed"
    assert r.payloads[0].address == PAY20 and r.payloads[0].instructions[0].raw == 2827801435757


@pytest.mark.parametrize("mutation", ["slot", "evaluation", "live", "quote"])
def test_replay_rejects_ineligible_evidence(mutation):
    data = load_cases()[CASE_ID].model_dump(mode="json")
    ref = data["inputs"]["evidence"][1]
    if mutation == "slot":
        ref["slot"] = CUTOFF_SLOT + 1
    elif mutation == "quote":
        ref["source_type"] = "liquidity_api"
    else:
        ref["use"] = mutation
    with pytest.raises(ValidationError):
        DemoCase.model_validate(data)
    if mutation == "evaluation":
        with pytest.raises(ValidationError):
            CaseInputs.model_validate(data["inputs"])


@pytest.mark.parametrize(
    "status,delay,expected", [(429, "1", 3), (503, None, 3), (401, None, 1), (429, "60", 1)]
)
def test_bounded_retries_and_redacted_failures(status, delay, expected):
    calls = []
    waits = []

    def fail(request):
        calls.append(request)
        return httpx.Response(
            status, headers={"retry-after": delay} if delay else {}, text="sensitive body"
        )

    api = Providers(httpx.Client(transport=httpx.MockTransport(fail)), settings(), waits.append)
    with pytest.raises(ProviderError) as exc:
        api.rpc("getBalance", [TREASURY])
    assert "sensitive" not in str(exc.value) and "api-key" not in str(exc.value)
    assert len(calls) == expected and len(waits) == expected - 1
    if delay == "1":
        assert waits == [1, 1]


def test_live_routes_reject_replay_cutoffs_and_api_hides_outcome():
    app.dependency_overrides[providers] = lambda: recorded("quote")
    try:
        c = TestClient(app)
        params = {"input_symbol": "SOL", "output_symbol": "USDC", "raw": 10**9, "slippage_bps": 50}
        path = "/api/evidence/live/quote"
        assert c.get(path, params=params).json()["quote"]["min_output"]["raw"] == 57019157
        assert c.get(path, params={**params, "as_of": CUTOFF.isoformat()}).status_code == 422
        assert c.get("/api/evidence/archive/quote", params=params).status_code == 422
        r = c.get(f"/api/cases/{CASE_ID}/inputs")
        assert r.status_code == 200 and "ground_truth" not in r.json()
        assert load_cases()[CASE_ID].ground_truth.outcomes[0].execution_signature not in r.text
    finally:
        app.dependency_overrides.pop(providers)


def test_held_out_transaction_cannot_be_relabelled_as_an_input():
    data = load_cases()[CASE_ID].model_dump(mode="json")
    data["inputs"]["evidence"][1]["locator"] = data["ground_truth"]["outcomes"][0][
        "execution_signature"
    ]
    with pytest.raises(ValidationError, match="Held-out transaction"):
        DemoCase.model_validate(data)


def test_transient_rpc_throttle_recovers_with_bounded_backoff():
    responses = iter([{"error": {"code": -32429}}, {"result": {"value": 0}}])
    waits = []
    api = Providers(
        httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=next(responses)))
        ),
        settings(),
        waits.append,
    )
    assert api.rpc("getBalance", [TREASURY]) == {"value": 0}
    assert waits == [0.25]


def test_archive_rejects_a_future_row_even_if_rpc_ignores_filter():
    def mutate(key, row):
        if key["method"] == "getTransactionsForAddress":
            row["result"]["data"][0]["slot"] = 359739384

    with pytest.raises(ProviderError, match="beyond cutoff"):
        historical_inventory(recorded("jip20_balance", mutate), TREASURY, 359739383)

import base64
import hashlib
import json

import pytest

from payday.agent.contracts import InvestigationResult
from payday.config import REPO_ROOT
from payday.governance_export import (
    AuthorizationPreflight,
    GovernanceExport,
    check_candidate,
    export_instructions,
)
from payday.integrations.spl_governance import BorshReader, decode_proposal
from payday.transaction_tools import PreparationError, Receipt, canonical

FOLDER = REPO_ROOT / "data/hardening"


def test_prospective_export_replays_and_borsh_round_trips():
    r = InvestigationResult.model_validate_json((FOLDER / "held-one-usdc.json").read_bytes())
    packet = GovernanceExport.model_validate_json((FOLDER / "governance-export.json").read_bytes())
    assert (
        export_instructions(r.funding_inputs, r.prepared, r.simulation, packet.authority_read)
        == packet
    )
    for item in packet.instructions:
        data = base64.b64decode(item.borsh_base64)
        assert hashlib.sha256(data).hexdigest() == item.sha256
        reader = BorshReader(data)
        assert reader.pubkey() == item.instruction.program_id
        assert [(reader.pubkey(), reader.u8(), reader.u8()) for _ in range(reader.u32())] == [
            (a.pubkey, a.is_signer, a.is_writable) for a in item.instruction.accounts
        ]
        assert reader.blob() == base64.b64decode(item.instruction.data) and reader.offset == len(
            data
        )
    authority = packet.authority_read
    body = json.loads(authority.response_json)
    body["value"][0]["owner"] = packet.treasury
    bad = Receipt.capture(authority.operation, authority.request_json, canonical(body))
    with pytest.raises(PreparationError, match="ownership"):
        export_instructions(r.funding_inputs, r.prepared, r.simulation, bad)
    assert packet.executed is False


def test_completed_proposal_cannot_authorize_new_instructions(monkeypatch):
    import payday.governance_export as module

    pre = AuthorizationPreflight.model_validate_json(
        (FOLDER / "governance-preflight.json").read_bytes()
    )
    packet = GovernanceExport.model_validate_json((FOLDER / "governance-export.json").read_bytes())

    def read(api, method, args):
        assert method == pre.accounts.operation and args == json.loads(pre.accounts.request_json)
        return pre.accounts

    monkeypatch.setattr(module, "rpc_receipt", read)
    assert check_candidate(None, packet, pre.proposal, 0, 0) == pre
    assert (
        pre.proposal_state == "Completed"
        and not pre.matches_instructions
        and not pre.execution_authorized
    )


def test_pyth_mandate_chain_and_agent_scope():
    evidence = json.loads((FOLDER / "pyth-mandate.json").read_bytes())
    for p in evidence["proposals"]:
        assert (
            decode_proposal(base64.b64decode(p["raw"]["value"]["data"][0])).state.value
            == p["state"]
            == "Completed"
        )
    rows = json.loads((FOLDER / "pyth-council-flows.json").read_bytes())
    assert rows["pagination_token"] is None and len(rows["rows"]) == len(
        {r["signature"] for r in rows["rows"]}
    )
    assert rows["rows"][0]["pre"] == 0
    for a, b in zip(rows["rows"], rows["rows"][1:], strict=False):
        assert a["post"] == b["pre"] and a["slot"] <= b["slot"]
    token = next(r for r in evidence["ops_tokens"]["value"] if r["pubkey"] == rows["account"])
    assert rows["rows"][-1]["post"] == int(
        token["account"]["data"]["parsed"]["info"]["tokenAmount"]["amount"]
    )
    result = InvestigationResult.model_validate_json(
        (FOLDER / "pyth-investigation.json").read_bytes()
    )
    assert result.status == "blocked" and result.prepared is None and result.simulation is None


def test_governance_http_tools_use_recorded_terms_and_current_authority():
    from fastapi.testclient import TestClient

    from payday.evidence_api import providers
    from payday.main import app

    packet = GovernanceExport.model_validate_json((FOLDER / "governance-export.json").read_bytes())
    checked = AuthorizationPreflight.model_validate_json(
        (FOLDER / "governance-preflight.json").read_bytes()
    )

    class RecordedRpc:
        def rpc(self, method, args):
            receipt = next(
                r
                for r in (packet.authority_read, checked.accounts)
                if r.operation == method and json.loads(r.request_json) == args
            )
            return json.loads(receipt.response_json)

    app.dependency_overrides[providers] = RecordedRpc
    try:
        with TestClient(app) as client:
            base = "/api/evidence/live/governance/exports/held-one-usdc"
            export = client.get(base)
            assert export.status_code == 200 and export.json()["hypothetical"]
            check = client.get(base + "/proposals/" + checked.proposal)
            assert check.status_code == 200 and check.json()["blockers"] == list(checked.blockers)
            assert (
                client.get("/api/evidence/live/governance/exports/held-inventory").status_code
                == 422
            )
    finally:
        del app.dependency_overrides[providers]

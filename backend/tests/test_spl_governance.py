import base64
import json
from datetime import UTC, timedelta
from pathlib import Path

import pytest

from payday.integrations.spl_governance import ProposalState, b58encode, decode_proposal

FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures" / "jito_proposals_base64.json").read_text()
)


def _decode(pubkey: str):  # type: ignore[no-untyped-def]
    return decode_proposal(base64.b64decode(FIXTURES[pubkey]))


def test_decodes_jip5_from_recorded_mainnet_bytes() -> None:
    p = _decode("4EGs4zsLDYNSyDyKVTTBQN4gHbNvBFPLQEQ2mBMdmkG9")
    assert p.name == "JIP-5: Bug Bounty Program"
    assert p.state is ProposalState.COMPLETED
    assert p.governing_token_mint == "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL"
    assert p.options[0].vote_weight == 10_640_114_672_793_754
    assert p.deny_vote_weight == 752_572_152_831
    assert p.all_transactions_executed
    assert p.voting_at is not None and p.voting_completed_at is not None
    assert p.voting_completed_at - p.voting_at == timedelta(days=5)
    assert p.voting_completed_at.astimezone(UTC).date().isoformat() == "2024-08-19"


def test_decodes_jip20() -> None:
    p = _decode("9jxZW8LxApcqxkFvd8bGUbPyCD8faUptCc3oFqWrFtrh")
    assert p.name.startswith("JIP 20")
    assert p.state is ProposalState.COMPLETED
    assert p.deny_vote_weight == 0
    assert p.executing_at is not None and p.executing_at.date().isoformat() == "2025-08-13"


def test_rejects_other_account_types() -> None:
    with pytest.raises(ValueError, match="not a ProposalV2"):
        decode_proposal(b"\x0d" + b"\x00" * 200)


def test_truncated_data_fails_loudly() -> None:
    raw = base64.b64decode(FIXTURES["4EGs4zsLDYNSyDyKVTTBQN4gHbNvBFPLQEQ2mBMdmkG9"])
    with pytest.raises(ValueError):
        decode_proposal(raw[:120])


def test_b58_leading_zeros() -> None:
    assert b58encode(bytes(32)) == "1" * 32

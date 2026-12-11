"""Structural and static guarantees that Payday never signs or broadcasts transactions."""

import re
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from payday.config import REPO_ROOT
from payday.contracts import DraftPurpose, SimulationResult, UnsignedTransactionDraft

TREASURY = "5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF"
NOW = datetime(2026, 12, 11, tzinfo=UTC)

FORBIDDEN = re.compile(
    r"sendTransaction|sendRawTransaction|send_transaction|send_raw_transaction|sendBundle"
    r"|send_bundle|signTransaction|sign_transaction|signAllTransactions|sign_message"
    r"|Keypair|from_seed_phrase|secretKey|private_key|mnemonic"
)
SOURCE_ROOTS = ("backend/src", "backend/scripts", "frontend/src")


def draft(**kw: object) -> UnsignedTransactionDraft:
    base: dict[str, object] = dict(
        id="d",
        purpose=DraftPurpose.OBLIGATION_PAYMENT,
        funding_leg_or_obligation_id="o",
        fee_payer=TREASURY,
        required_signers=(TREASURY,),
        message_base64="AQID",
    )
    base.update(kw)
    return UnsignedTransactionDraft.model_validate(base)


def test_draft_is_unsigned_and_unbroadcast() -> None:
    d = draft(simulation=SimulationResult(simulated_at=NOW, slot=1))
    assert d.signed is False and d.broadcast is False and d.simulation is not None
    assert d.simulation.sig_verify is False and d.simulation.succeeded


@pytest.mark.parametrize("field", ["signed", "broadcast"])
def test_signed_or_broadcast_drafts_cannot_exist(field: str) -> None:
    with pytest.raises(ValidationError):
        draft(**{field: True})


def test_simulation_cannot_claim_signature_verification() -> None:
    with pytest.raises(ValidationError):
        SimulationResult(simulated_at=NOW, slot=1, sig_verify=True)  # type: ignore[arg-type]


def test_invalid_message_rejected() -> None:
    with pytest.raises(ValidationError):
        draft(message_base64="not base64!")


def test_no_signing_or_broadcast_code_paths() -> None:
    offenders = []
    for root in SOURCE_ROOTS:
        for path in (REPO_ROOT / root).rglob("*"):
            if path.suffix not in {".py", ".ts", ".tsx"} or not path.is_file():
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if FORBIDDEN.search(line):
                    offenders.append(f"{path.relative_to(REPO_ROOT)}:{n}")
    assert offenders == []

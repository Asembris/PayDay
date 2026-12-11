import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from payday.cases import CASES_DIR, load_cases
from payday.contracts import CaseMode, DemoCase, ObligationStatus
from payday.money import div

EXPECTED = {
    "jip5-bug-bounty-2024",
    "jip20-tiprouter-reimbursement-2025",
    "jip41-subdao-strategy-2027",
}


def test_all_demo_cases_load() -> None:
    assert set(load_cases()) == EXPECTED


def test_replays_are_executed_and_cited() -> None:
    for c in load_cases().values():
        if c.mode is CaseMode.REPLAY:
            for o in c.obligations:
                assert o.status is ObligationStatus.EXECUTED
                assert o.executed_at is not None and o.executed_at > c.as_of
                assert o.execution_signature in {e.locator for e in c.evidence}


def test_jip41_is_proposed_not_approved() -> None:
    case = load_cases()["jip41-subdao-strategy-2027"]
    assert {o.status for o in case.obligations} == {ObligationStatus.PROPOSED}
    assert sum(o.amount for o in case.obligations) == Decimal(3_500_000)


def test_jip20_payment_share_of_native_sol() -> None:
    case = load_cases()["jip20-tiprouter-reimbursement-2025"]
    sol = case.treasury.holdings[0].amount.ui
    share = div(case.obligations[0].amount, sol)
    assert sol == Decimal("3102.565276948")
    assert share.quantize(Decimal("0.0001")) == Decimal("0.9114")


def test_unknown_evidence_reference_is_rejected() -> None:
    raw = json.loads((CASES_DIR / "jip5_bug_bounty_2024.json").read_text(encoding="utf-8"))
    raw["obligations"][0]["evidence_ids"].append("does.not.exist")
    with pytest.raises(ValidationError, match="unknown evidence"):
        DemoCase.model_validate(raw)


def test_live_case_excludes_nothing_silently() -> None:
    case = load_cases()["jip41-subdao-strategy-2027"]
    assert case.treasury.excluded_note

import json
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from payday.cases import CASES_DIR, load_cases
from payday.config import REPO_ROOT
from payday.contracts import CaseMode, DemoCase, HoldingsCompleteness, ObligationStatus
from payday.money import div

EXPECTED = {
    "jip8-tiprouter-rent-2024",
    "jip5-bug-bounty-2024",
    "jip20-tiprouter-reimbursement-2025",
    "jip41-subdao-strategy-2027",
}


def _raw(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((CASES_DIR / name).read_text(encoding="utf-8"))
    return data


def test_all_demo_cases_load() -> None:
    assert set(load_cases()) == EXPECTED


def test_replay_inputs_contain_no_future_data() -> None:
    for c in load_cases().values():
        assert all(e.observed_at <= c.inputs.as_of for e in c.inputs.evidence)
        if c.mode is CaseMode.REPLAY:
            assert c.ground_truth is not None
            for o in c.inputs.obligations:
                expected = (
                    ObligationStatus.PROPOSED
                    if c.id == "jip8-tiprouter-rent-2024"
                    else ObligationStatus.APPROVED
                )
                assert o.status is expected
                assert o.executed_at is None and o.execution_signature is None
            # Execution signatures appear only in ground truth.
            sigs = {out.execution_signature for out in c.ground_truth.outcomes}
            dumped = c.inputs.model_dump_json()
            assert not any(s and s in dumped for s in sigs)
            for out in c.ground_truth.outcomes:
                assert out.executed_at is not None and out.executed_at > c.inputs.as_of


def test_input_evidence_after_as_of_is_rejected() -> None:
    raw = _raw("jip5_bug_bounty_2024.json")
    raw["inputs"]["evidence"][0]["observed_at"] = "2024-08-20T06:57:27Z"
    with pytest.raises(ValidationError, match="future leakage"):
        DemoCase.model_validate(raw)


def test_executed_obligation_in_replay_inputs_is_rejected() -> None:
    raw = _raw("jip5_bug_bounty_2024.json")
    o = raw["inputs"]["obligations"][0]
    o.update(status="executed", executed_at="2024-08-20T06:57:27Z", execution_signature="sig")
    with pytest.raises(ValidationError, match="executed after as_of"):
        DemoCase.model_validate(raw)


def test_replay_requires_ground_truth_and_live_forbids_it() -> None:
    raw = _raw("jip5_bug_bounty_2024.json")
    raw.pop("ground_truth")
    with pytest.raises(ValidationError, match="ground truth"):
        DemoCase.model_validate(raw)
    live = _raw("jip41_subdao_strategy_2027.json")
    live["ground_truth"] = _raw("jip5_bug_bounty_2024.json")["ground_truth"]
    with pytest.raises(ValidationError):
        DemoCase.model_validate(live)


def test_historical_holdings_are_labelled_partial() -> None:
    for c in load_cases().values():
        snap = c.inputs.treasury
        expected = (
            HoldingsCompleteness.PARTIAL
            if c.mode is CaseMode.REPLAY
            else HoldingsCompleteness.FILTERED
        )
        assert snap.completeness is expected
        assert snap.excluded_note


def test_partial_snapshot_without_explanation_is_rejected() -> None:
    raw = _raw("jip20_tiprouter_reimbursement_2025.json")
    raw["inputs"]["treasury"]["excluded_note"] = None
    with pytest.raises(ValidationError, match="explain what is missing"):
        DemoCase.model_validate(raw)


def test_jip41_is_proposed_not_approved() -> None:
    case = load_cases()["jip41-subdao-strategy-2027"]
    assert {o.status for o in case.inputs.obligations} == {ObligationStatus.PROPOSED}
    assert sum(o.amount for o in case.inputs.obligations) == Decimal(3_500_000)


def test_jip20_payment_share_of_native_sol() -> None:
    case = load_cases()["jip20-tiprouter-reimbursement-2025"]
    sol = case.inputs.treasury.holdings[0].amount.ui
    share = div(case.inputs.obligations[0].amount, sol)
    assert sol == Decimal("3102.565276948")
    assert share.quantize(Decimal("0.0001")) == Decimal("0.9114")


def test_ground_truth_matches_payload_amounts() -> None:
    for c in load_cases().values():
        if c.ground_truth is None:
            continue
        amounts = {o.id: o.amount for o in c.inputs.obligations}
        for out in c.ground_truth.outcomes:
            if c.id == "jip8-tiprouter-rent-2024":
                assert out.settled_asset != c.inputs.obligations[0].denomination_asset
                assert out.executed_at and out.executed_at > c.inputs.as_of
            else:
                assert out.settled_amount == amounts[out.obligation_id]
                assert out.executed_at - c.inputs.as_of < timedelta(minutes=5)  # type: ignore[operator]


def test_unknown_evidence_reference_is_rejected() -> None:
    raw = _raw("jip5_bug_bounty_2024.json")
    raw["inputs"]["obligations"][0]["evidence_ids"].append("does.not.exist")
    with pytest.raises(ValidationError, match="unknown evidence"):
        DemoCase.model_validate(raw)


def test_evidence_references_are_durable() -> None:
    for c in load_cases().values():
        evidence = c.inputs.evidence + (c.ground_truth.evidence if c.ground_truth else ())
        for e in evidence:
            if e.artifact:
                assert (REPO_ROOT / e.artifact).is_file(), e.artifact
            assert not (e.url and "github.com" in e.url), e.id


def test_branch_specific_url_is_rejected() -> None:
    raw = _raw("jip41_subdao_strategy_2027.json")
    raw["inputs"]["evidence"][1]["url"] = "https://github.com/o/r/blob/some-branch/x.json"
    with pytest.raises(ValidationError, match="not durable"):
        DemoCase.model_validate(raw)

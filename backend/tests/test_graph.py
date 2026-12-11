from datetime import timedelta

from payday.agent.graph import run_audit
from payday.cases import load_cases


def test_replay_cases_have_no_blocking_issues() -> None:
    for cid in ("jip5-bug-bounty-2024", "jip20-tiprouter-reimbursement-2025"):
        result = run_audit(load_cases()[cid])
        assert result["issues"] == []
        assert len(result["open_obligation_ids"]) == 1


def test_jip41_blockers_are_reported_per_obligation() -> None:
    result = run_audit(load_cases()["jip41-subdao-strategy-2027"])
    codes = {(i["obligation_id"], i["code"]) for i in result["issues"]}
    for oid in result["open_obligation_ids"]:
        assert {
            (oid, "not_approved"),
            (oid, "pricing_rule_unspecified"),
            (oid, "payee_unknown"),
        } <= codes


def test_obligation_settled_before_as_of_is_not_open() -> None:
    case = load_cases()["jip5-bug-bounty-2024"]
    later = case.model_copy(update={"as_of": case.obligations[0].executed_at + timedelta(days=1)})  # type: ignore[operator]
    assert run_audit(later)["open_obligation_ids"] == []

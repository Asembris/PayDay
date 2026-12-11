import hashlib
import json

from payday.agent.contracts import InvestigationReport, InvestigationResult
from payday.agent.verification import deterministic_rejections
from payday.config import REPO_ROOT

FOLDER = REPO_ROOT / "data/hardening"


def test_frozen_panel_and_all_individual_outcomes():
    panel = json.loads((FOLDER / "panel.json").read_bytes())
    scores = {
        r["id"]: r
        for line in (FOLDER / "scores.jsonl").read_text().splitlines()
        if (r := json.loads(line))
    }
    assert len(scores) == len(panel) == 40 and sum(r["expected_valid"] for r in panel) == 10
    assert len({r["source"] for r in panel if r["held_out"]}) == 3
    for row in panel:
        raw = (REPO_ROOT / row["source"]).read_bytes()
        lf = raw.replace(b"\r\n", b"\n")
        assert row["source_sha256"] in {
            hashlib.sha256(v).hexdigest() for v in (lf, lf.replace(b"\n", b"\r\n"))
        }
        source = InvestigationResult.model_validate_json(raw)
        score = scores[row["id"]]
        assert score["deterministic"] == deterministic_rejections(
            source.report, InvestigationReport.model_validate(row["candidate"])
        )
        assert set(score["combined"]) == set(score["deterministic"]) | set(score["astra"])
        assert score["call"]["model"].startswith("gpt-6.2-astra")

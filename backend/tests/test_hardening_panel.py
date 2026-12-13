import hashlib
import json

import pytest

from payday.agent.contracts import NVIDIA_VERIFIER, InvestigationReport, InvestigationResult
from payday.agent.verification import deterministic_rejections
from payday.config import REPO_ROOT

FOLDER = REPO_ROOT / "data/hardening"


@pytest.mark.parametrize("method", ["astra", "nvidia"])
def test_frozen_panel_and_all_individual_outcomes(method):
    folder = FOLDER if method == "astra" else REPO_ROOT / "data/nvidia"
    panel = json.loads((FOLDER / "panel.json").read_bytes())
    scores = {
        r["id"]: r
        for line in (folder / "scores.jsonl").read_text().splitlines()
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
        assert set(score["combined"]) == set(score["deterministic"]) | set(score[method])
        if method == "nvidia":
            assert score["attempts"] >= 1
            assert score["call"]["model"] == NVIDIA_VERIFIER
            assert score["call"]["cost_usd"] is None
        else:
            assert score["call"]["model"].startswith("gpt-6.2-astra")

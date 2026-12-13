"""Replay the capture commands with local fixtures and sentinel release files."""

import sys

import pytest

from payday import captures, funding_demo, simulation_demo


@pytest.mark.parametrize(
    "demo,constant,model,operation,filename",
    [
        (funding_demo, "CAPTURE", funding_demo.FundingExample, "capture", "funding.json"),
        (simulation_demo, "RECORD", simulation_demo.Demonstration, "run", "simulation.json"),
    ],
)
def test_new_observations_never_replace_published_evidence(
    tmp_path, monkeypatch, demo, constant, model, operation, filename
):
    fixture = model.model_validate_json(getattr(demo, constant).read_bytes())
    released = tmp_path / "data" / filename
    released.parent.mkdir()
    released.write_bytes(b"immutable")
    monkeypatch.setattr(captures, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(demo, constant, released)
    monkeypatch.setattr(demo, operation, lambda api: fixture)
    monkeypatch.setattr(sys, "argv", ["demo", "--capture"])
    demo.main()
    demo.main()
    assert released.read_bytes() == b"immutable"
    outputs = list((tmp_path / ".payday" / "captures").glob(f"*/{filename}"))
    assert len(outputs) == 2
    assert all(model.model_validate_json(p.read_bytes()) == fixture for p in outputs)

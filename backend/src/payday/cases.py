"""Load and validate the reproducible demo cases in ``data/demo_cases``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from payday.config import REPO_ROOT
from payday.contracts import DemoCase

CASES_DIR = REPO_ROOT / "data" / "demo_cases"


def load_case_file(path: Path) -> DemoCase:
    return DemoCase.model_validate_json(path.read_text(encoding="utf-8"))


@lru_cache
def load_cases() -> dict[str, DemoCase]:
    cases = [load_case_file(p) for p in sorted(CASES_DIR.glob("*.json"))]
    by_id = {c.id: c for c in cases}
    if len(by_id) != len(cases):
        raise ValueError("duplicate demo case ids")
    return by_id

"""FastAPI entrypoint. Read-only Solana tools and explicit metered agent investigations."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from payday import __version__
from payday.agent.api import LiveRequestSizeLimit
from payday.agent.api import router as investigation_router
from payday.agent.graph import run_audit
from payday.cases import load_cases
from payday.contracts import CaseInputs, DemoCase, FundingPlan, TreasuryPolicy
from payday.evidence_api import router as evidence_router
from payday.evidence_api import scope_error
from payday.funding import evaluate
from payday.integrations.scope import UnsupportedScopeError
from payday.records_api import router as records_router

app = FastAPI(title="Payday", version=__version__)
app.add_middleware(LiveRequestSizeLimit)
app.add_exception_handler(UnsupportedScopeError, scope_error)
app.include_router(evidence_router)
app.include_router(investigation_router)
app.include_router(records_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/api/cases")
def list_cases() -> list[dict[str, Any]]:
    return [
        {
            "id": c.id,
            "title": c.title,
            "mode": c.mode,
            "as_of": c.inputs.as_of,
            "obligations": len(c.inputs.obligations),
            "has_ground_truth": c.ground_truth is not None,
        }
        for c in load_cases().values()
    ]


def _case(case_id: str) -> DemoCase:
    case = load_cases().get(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="unknown case")
    return case


@app.get("/api/cases/{case_id}", response_model=DemoCase)
def get_case(case_id: str) -> DemoCase:
    return _case(case_id)


@app.get("/api/cases/{case_id}/inputs")
def get_case_inputs(case_id: str) -> CaseInputs:
    return _case(case_id).inputs


@app.get("/api/cases/{case_id}/audit")
def audit_case(case_id: str) -> dict[str, Any]:
    result = run_audit(_case(case_id).inputs)
    return {
        "case_id": case_id,
        "open_obligation_ids": result.get("open_obligation_ids", []),
        "issues": result.get("issues", []),
        "readiness": result.get("readiness"),
    }


@app.get("/api/cases/{case_id}/funding")
def funding_case(case_id: str) -> FundingPlan:
    case = _case(case_id)
    return evaluate(case.inputs, case.mode, TreasuryPolicy(id="default"))


def mount_frontend(target: FastAPI, directory: Path) -> None:
    """Serve the built frontend from the API origin. Registered last, so ``/api`` routes win."""
    if not (directory / "index.html").is_file():
        raise RuntimeError(f"PAYDAY_STATIC_DIR has no index.html: {directory}")
    target.mount("/", StaticFiles(directory=directory, html=True), name="frontend")


# The production image sets this; local development keeps the Vite dev server and its proxy.
if static_dir := os.environ.get("PAYDAY_STATIC_DIR"):
    mount_frontend(app, Path(static_dir))

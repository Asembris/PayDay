"""Free, offline GET replays of committed captures for the product experience.

Nothing here reads a provider, calls a model or builds a transaction. Policy what-ifs re-run the
deterministic M3 engine over the committed December 11 funding capture at its original cutoff.
"""

from __future__ import annotations

from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from payday.config import REPO_ROOT
from payday.contracts import CaseMode, FundingPlan
from payday.funding import evaluate
from payday.funding_market import FundingInputs

router = APIRouter(prefix="/api/records", tags=["Records"])

CAPTURE = REPO_ROOT / "data" / "funding" / "hypothetical-usdc.json"
ARTIFACTS: dict[str, tuple[Path, str]] = {
    "multiswap": (REPO_ROOT / "data/hardening", "multiswap-reserves.json"),
    "multiswap-blocked": (REPO_ROOT / "data/hardening", "multiswap-blocked.json"),
    "adversarial": (REPO_ROOT / "data/verification", "adversarial-*.json"),
}


@cache
def capture() -> FundingInputs:
    return FundingInputs.model_validate_json(CAPTURE.read_bytes())


class PolicyWhatIf(BaseModel):
    """Overrides applied to the committed capture. Omitted fields keep the recorded policy."""

    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(Decimal(100), gt=0, le=1000, decimal_places=6)
    max_price_impact: Decimal | None = Field(None, ge=0, le=1)
    max_share_of_holding_sold: Decimal | None = Field(None, gt=0, le=1)
    max_market_deviation: Decimal | None = Field(None, ge=0, lt=1)
    max_daily_volume_share: Decimal | None = Field(None, gt=0, le=1)
    max_pool_reserve_share: Decimal | None = Field(None, gt=0, le=1)
    fee_budget_lamports_per_operation: int | None = Field(None, gt=0, le=10**10)


@router.get("/funding/capture")
def funding_capture() -> FundingInputs:
    return capture()


@router.get("/funding/plan")
def funding_plan(params: Annotated[PolicyWhatIf, Query()]) -> FundingPlan:
    example = capture()
    overrides = params.model_dump(exclude={"amount"}, exclude_none=True)
    policy = example.policy.model_copy(update={**overrides, "id": "what-if"} if overrides else {})
    obligation = example.inputs.obligations[0].model_copy(update={"amount": params.amount})
    inputs = example.inputs.model_copy(update={"obligations": (obligation,)})
    return evaluate(inputs, CaseMode.LIVE, policy, markets=example.markets, quotes=example.quotes)


@router.get("/artifacts/{name}")
def artifact(name: str) -> Response:
    entry = ARTIFACTS.get(name)
    if entry is None:
        raise HTTPException(404, "Unknown recorded artifact")
    folder, pattern = entry
    match = sorted(folder.glob(pattern))
    if len(match) != 1:
        raise HTTPException(404, "Recorded artifact unavailable")
    return Response(match[0].read_bytes(), media_type="application/json")

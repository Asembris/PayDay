"""GET-only evidence tools. Live routes reject historical query parameters."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from decimal import DecimalException
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from payday.config import get_settings
from payday.contracts import Asset
from payday.contracts.common import SolanaAddress, UtcDatetime
from payday.contracts.conversion import HistoricalQuoteUnavailable
from payday.contracts.jupiter import QuoteRead
from payday.integrations.assets import asset_by_symbol
from payday.integrations.governance import (
    ExecutionRead,
    Payload,
    ProposalRead,
    Reconciliation,
    current_proposal,
    executed_transfers,
    inserted_payload,
    reconcile,
)
from payday.integrations.http import make_client
from payday.integrations.market import (
    HistoricalMarket,
    SpotMarket,
    historical_market,
    historical_quote,
    quote,
    spot,
)
from payday.integrations.provider import ProviderError, Providers
from payday.integrations.scope import ScopeErrorResponse, UnsupportedScopeError
from payday.integrations.spl_governance import JITO_GOVERNANCE_PROGRAM
from payday.integrations.treasury import Inventory, historical_inventory, inventory

router = APIRouter(prefix="/api/evidence", tags=["Evidence"])


def scope_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, UnsupportedScopeError)
    return JSONResponse(
        status_code=422, content=ScopeErrorResponse(detail=exc.detail).model_dump(mode="json")
    )


def providers() -> Iterator[Providers]:
    with make_client() as client:
        try:
            yield Providers(client, get_settings())
        except UnsupportedScopeError:
            raise
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from None
        except (KeyError, IndexError, TypeError, DecimalException, OverflowError, ValueError):
            raise HTTPException(502, "Invalid upstream evidence") from None


API = Annotated[Providers, Depends(providers)]


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Slot(Params):
    slot: int = Field(ge=1)


class GovernanceParams(Params):
    program: SolanaAddress = JITO_GOVERNANCE_PROGRAM


class GovernanceSlot(Slot, GovernanceParams):
    pass


class Accounts(Slot):
    token_account: list[SolanaAddress] = Field(default_factory=list, max_length=12)


class History(Params):
    as_of: UtcDatetime


class SwapParams(Params):
    input_symbol: str
    output_symbol: str
    raw: int = Field(gt=0, lt=2**64)
    slippage_bps: int = Field(ge=0, le=10000)


class QuoteParams(SwapParams):
    max_age_seconds: int = Field(default=60, ge=0, le=3600)


class ArchiveQuoteParams(SwapParams, History):
    pass


class ForumRevision(GovernanceSlot):
    post: int = Field(gt=0)
    revision: int = Field(gt=0)


@router.get("/live/treasuries/{owner}")
def live_inventory(owner: SolanaAddress, query: Annotated[Params, Query()], api: API) -> Inventory:
    return inventory(api, owner)


@router.get("/archive/treasuries/{owner}")
def archived_inventory(
    owner: SolanaAddress, query: Annotated[Accounts, Query()], api: API
) -> Inventory:
    if len(set(query.token_account)) != len(query.token_account) or owner in query.token_account:
        raise HTTPException(422, "Duplicate account")
    return historical_inventory(api, owner, query.slot, tuple(query.token_account))


@router.get("/live/markets/{symbol}")
def live_market(symbol: str, query: Annotated[Params, Query()], api: API) -> SpotMarket:
    return spot(api, asset_by_symbol(symbol))


@router.get("/archive/markets/{symbol}")
def market_history(symbol: str, query: Annotated[History, Query()], api: API) -> HistoricalMarket:
    if query.as_of > datetime.now(query.as_of.tzinfo):
        raise HTTPException(422, "Historical cutoff is in the future")
    return historical_market(api, asset_by_symbol(symbol), query.as_of)


def quote_assets(query: SwapParams) -> tuple[Asset, Asset]:
    source, target = asset_by_symbol(query.input_symbol), asset_by_symbol(query.output_symbol)
    if source == target or {source.symbol, target.symbol} == {"SOL", "wSOL"}:
        raise HTTPException(422, "Quote requires different mints")
    return source, target


@router.get("/live/quote")
def live_quote(query: Annotated[QuoteParams, Query()], api: API) -> QuoteRead:
    source, target = quote_assets(query)
    return quote(api, source, target, query.raw, query.slippage_bps, query.max_age_seconds)


@router.get("/archive/quote")
def archive_quote(query: Annotated[ArchiveQuoteParams, Query()]) -> HistoricalQuoteUnavailable:
    source, target = quote_assets(query)
    if query.as_of > datetime.now(query.as_of.tzinfo):
        raise HTTPException(422, "Historical cutoff is in the future")
    return historical_quote(source, target, query.raw, query.as_of, query.slippage_bps)


@router.get("/live/proposals/{proposal}")
def proposal_details(
    proposal: SolanaAddress, query: Annotated[GovernanceParams, Query()], api: API
) -> ProposalRead:
    return current_proposal(api, proposal, program=query.program)


@router.get("/archive/proposals/{proposal}/payloads/{address}")
def proposal_payload(
    proposal: SolanaAddress,
    address: SolanaAddress,
    query: Annotated[GovernanceSlot, Query()],
    api: API,
) -> Payload:
    return inserted_payload(api, proposal, address, query.slot, program=query.program)


@router.get("/archive/proposals/{proposal}/payloads/{address}/reconciliation")
def reconciliation(
    proposal: SolanaAddress,
    address: SolanaAddress,
    query: Annotated[ForumRevision, Query()],
    api: API,
) -> Reconciliation:
    return reconcile(
        api, query.post, query.revision, proposal, address, query.slot, program=query.program
    )


@router.get("/evaluation/proposals/{proposal}/executions/{signature}")
def execution(
    proposal: SolanaAddress,
    signature: SolanaAddress,
    query: Annotated[GovernanceSlot, Query()],
    api: API,
) -> ExecutionRead:
    return executed_transfers(api, proposal, signature, query.slot, program=query.program)

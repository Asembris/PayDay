"""Shared primitives: assets, amounts and evidence provenance."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from payday.money import from_base_units

BASE58 = r"^[1-9A-HJ-NP-Za-km-z]{32,88}$"
WRAPPED_SOL_MINT = "So11111111111111111111111111111111111111112"

SolanaAddress = Annotated[str, Field(pattern=BASE58)]


def _utc(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware (UTC)")
    return v


UtcDatetime = Annotated[datetime, AfterValidator(_utc)]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", ser_json_inf_nan="strings")


class Asset(Frozen):
    symbol: str
    mint: SolanaAddress | None = Field(None, description="SPL mint; None for native SOL")
    decimals: int = Field(ge=0, le=18)
    coingecko_id: str | None = None

    @property
    def is_native_sol(self) -> bool:
        return self.mint is None


class TokenAmount(Frozen):
    """An exact on-chain quantity: integer base units plus the asset that defines decimals."""

    asset: Asset
    raw: int = Field(ge=0)

    @property
    def ui(self) -> Decimal:
        return from_base_units(self.raw, self.asset.decimals)


class SourceType(StrEnum):
    GOVERNANCE_FORUM = "governance_forum"
    ONCHAIN_PROPOSAL = "onchain_proposal"
    ONCHAIN_TRANSACTION = "onchain_transaction"
    ONCHAIN_ACCOUNT = "onchain_account"
    SIMULATION_RPC = "simulation_rpc"
    MARKET_API = "market_api"
    LIQUIDITY_API = "liquidity_api"
    DERIVED = "derived"


class Evidence(Frozen):
    """Where a fact came from, precisely enough for a third party to re-check it."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.:-]*$")
    use: Literal["live", "archive", "evaluation"] | None = None
    source_type: SourceType
    description: str
    url: str | None = None
    locator: str | None = Field(
        None, description="Account address, transaction signature or API path"
    )
    slot: int | None = Field(None, ge=0)
    artifact: str | None = Field(
        None,
        pattern=r"^(docs|data)/[A-Za-z0-9_./-]+$",
        description="Repo-relative path of a committed snapshot; durable across branches",
    )
    observed_at: UtcDatetime
    retrieved_at: UtcDatetime
    derived_from: tuple[str, ...] = ()
    content_sha256: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _locatable(self) -> Evidence:
        if self.source_type is SourceType.DERIVED:
            if not self.derived_from:
                raise ValueError("derived evidence must list the evidence it was derived from")
        elif not (self.url or self.locator):
            raise ValueError("primary evidence needs a url or an on-chain locator")
        if self.url and ("/blob/" in self.url or "/tree/" in self.url):
            raise ValueError("branch-specific repository URLs are not durable; use `artifact`")
        return self

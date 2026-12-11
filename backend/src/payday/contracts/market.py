"""Market prices and executable-liquidity quotes. Quotes are read-only observations."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import Field

from payday.contracts.common import Asset, Frozen, TokenAmount, UtcDatetime


class PriceSource(StrEnum):
    COINGECKO = "coingecko"
    COINGECKO_ONCHAIN = "coingecko_onchain"
    JUPITER = "jupiter"


class PriceObservation(Frozen):
    asset: Asset
    usd_price: Decimal = Field(gt=0)
    source: PriceSource
    observed_at: UtcDatetime
    evidence_id: str


class LiquidityQuote(Frozen):
    """A Jupiter route quote. ``price_impact`` is a fraction (0.0294 == 2.94%)."""

    input: TokenAmount
    output: TokenAmount
    price_impact: Decimal = Field(ge=0)
    slippage_bps: int = Field(ge=0, le=10_000)
    route_hops: int = Field(ge=1)
    context_slot: int = Field(ge=0)
    observed_at: UtcDatetime
    evidence_id: str

"""Market prices and executable-liquidity quotes. Quotes are read-only observations."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import Field, model_validator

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
    """A Jupiter route quote.

    ``output`` is the expected amount; ``min_output`` is the guaranteed floor after slippage
    (Jupiter ``otherAmountThreshold``). Funding coverage must use ``min_output``.
    ``price_impact`` is a fraction (0.0294 == 2.94%).
    """

    input: TokenAmount
    output: TokenAmount
    min_output: TokenAmount
    price_impact: Decimal = Field(ge=0)
    slippage_bps: int = Field(ge=0, le=10_000)
    route_hops: int = Field(ge=1)
    context_slot: int = Field(ge=0)
    observed_at: UtcDatetime
    evidence_id: str

    @model_validator(mode="after")
    def _floor(self) -> LiquidityQuote:
        if self.min_output.asset != self.output.asset:
            raise ValueError("min_output must be in the output asset")
        if self.min_output.raw > self.output.raw:
            raise ValueError("min_output cannot exceed expected output")
        if self.input.asset == self.output.asset:
            raise ValueError("a swap needs different input and output assets")
        return self

    def age_seconds(self, now: datetime) -> float:
        return (now - self.observed_at).total_seconds()

    def is_fresh(self, now: datetime, max_age_seconds: int) -> bool:
        return 0 <= self.age_seconds(now) <= max_age_seconds

"""Evidence contracts for converting staked tokens and for unavailable historical quotes."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from payday.contracts.common import Asset, Frozen, SolanaAddress, TokenAmount, UtcDatetime
from payday.money import div


class HistoricalQuoteUnavailable(Frozen):
    """A historical DEX request for which Payday has no executable observation."""

    status: Literal["unavailable"] = "unavailable"
    reason: Literal["no_historical_quote_source"] = "no_historical_quote_source"
    as_of: UtcDatetime
    input: TokenAmount
    output_asset: Asset
    slippage_bps: int | None = Field(None, ge=0, le=10_000)

    @model_validator(mode="after")
    def _pair(self) -> HistoricalQuoteUnavailable:
        if self.input.raw <= 0 or self.input.asset.mint == self.output_asset.mint:
            raise ValueError("A quote request needs a positive input and distinct assets")
        return self


class StakingRedemption(Frozen):
    """Observed protocol redemption terms for a specified amount and settlement path."""

    kind: Literal["staking_redemption"] = "staking_redemption"
    stake_pool: SolanaAddress
    input: TokenAmount
    gross_output: TokenAmount
    redemption_fee: TokenAmount = Field(description="Protocol fee charged in input or output units")
    net_output: TokenAmount
    conversion_rate: Decimal = Field(gt=0, description="Gross output per unit actually redeemed")
    observed_at: UtcDatetime
    available_at: UtcDatetime = Field(description="When the output becomes spendable")
    rate_evidence_id: str = Field(min_length=1)
    fee_evidence_id: str = Field(min_length=1)
    timing_evidence_id: str = Field(min_length=1)

    @field_validator("conversion_rate", mode="before")
    @classmethod
    def _exact_rate(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("Use an exact decimal for the redemption rate")
        return value

    @model_validator(mode="after")
    def _terms(self) -> StakingRedemption:
        source, target = self.input.asset, self.gross_output.asset
        if source.mint is None or source.mint == target.mint or self.net_output.asset != target:
            raise ValueError("Redemption requires a staked mint and a distinct settlement asset")
        if self.redemption_fee.asset not in (source, target):
            raise ValueError("Redemption fee must be denominated in input or output units")
        if self.redeemed_raw <= 0 or self.net_output.raw <= 0:
            raise ValueError("Redemption requires positive redeemed input and proceeds")
        output_fee = self.redemption_fee.raw if self.redemption_fee.asset == target else 0
        if self.net_output.raw != self.gross_output.raw - output_fee:
            raise ValueError("Net redemption proceeds do not reconcile with the fee")
        redeemed = TokenAmount(asset=source, raw=self.redeemed_raw)
        if self.conversion_rate != div(self.gross_output.ui, redeemed.ui):
            raise ValueError("Redemption rate does not reconcile with the redeemed amount")
        if self.available_at < self.observed_at:
            raise ValueError("Redemption availability predates the observation")
        return self

    @property
    def redeemed_raw(self) -> int:
        return self.input.raw - (
            self.redemption_fee.raw if self.redemption_fee.asset == self.input.asset else 0
        )

    @property
    def evidence_ids(self) -> tuple[str, str, str]:
        return self.rate_evidence_id, self.fee_evidence_id, self.timing_evidence_id

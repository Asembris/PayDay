"""Treasury policy: the hard limits every funding plan is checked against."""

from __future__ import annotations

from decimal import Decimal

from pydantic import Field, field_validator

from payday.contracts.common import Frozen, TokenAmount


class TreasuryPolicy(Frozen):
    id: str
    max_price_impact: Decimal = Field(
        Decimal("0.01"), ge=0, le=1, description="Max fraction lost to price impact per swap"
    )
    max_slippage_bps: int = Field(50, ge=0, le=10_000)
    max_share_of_holding_sold: Decimal = Field(
        Decimal("0.25"), gt=0, le=1, description="Max fraction of any single holding sold"
    )
    reserves: tuple[TokenAmount, ...] = Field(
        (), description="Per-asset minimum balances that must remain after all payments"
    )
    spending_limits: tuple[TokenAmount, ...] = Field(
        (),
        description="Maximum cumulative outflow per asset across payments, conversion inputs and fees",
    )
    min_post_payment_reserve_usd: Decimal = Field(Decimal(0), ge=0)
    usd_buffer_for_usd_obligations: Decimal = Field(
        Decimal("0.10"), ge=0, le=1, description="Extra cover for USD-denominated obligations"
    )
    max_quote_age_seconds: int = Field(120, gt=0)
    max_observation_age_seconds: int = Field(900, gt=0)
    max_market_deviation: Decimal = Field(Decimal("0.10"), ge=0, lt=1)
    max_daily_volume_share: Decimal = Field(Decimal("0.001"), gt=0, le=1)
    max_pool_reserve_share: Decimal = Field(Decimal("0.001"), gt=0, le=1)
    fee_budget_lamports_per_operation: int = Field(100_000, gt=0)
    require_human_approval: bool = Field(
        True, description="Payday never signs; plans are always advisory"
    )

    @field_validator(
        "max_price_impact",
        "max_share_of_holding_sold",
        "min_post_payment_reserve_usd",
        "usd_buffer_for_usd_obligations",
        "max_market_deviation",
        "max_daily_volume_share",
        "max_pool_reserve_share",
        mode="before",
    )
    @classmethod
    def _exact_limit(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("Policy limits require exact decimal values")
        return value

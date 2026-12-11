"""Treasury obligations and their governance lifecycle."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import Field, field_validator, model_validator

from payday.contracts.common import Asset, Frozen, SolanaAddress, UtcDatetime


class ObligationStatus(StrEnum):
    """Lifecycle of an obligation, strictly from evidence.

    HYPOTHETICAL - constructed scenario; no governance artefact exists.
    PROPOSED     - published proposal; no successful on-chain vote.
    APPROVED     - on-chain vote succeeded; payment not yet executed.
    EXECUTED     - payment executed on-chain (historical once in the past).
    REJECTED     - vote defeated or proposal cancelled.
    """

    HYPOTHETICAL = "hypothetical"
    PROPOSED = "proposed"
    APPROVED = "approved"
    EXECUTED = "executed"
    REJECTED = "rejected"


class Denomination(StrEnum):
    TOKEN = "token"  # noqa: S105 - fixed token quantity, e.g. 1,000,000 JTO
    USD = "usd"  # USD value settled in a token at a pricing rule, e.g. $1.5M in JitoSOL


class PricingRule(StrEnum):
    REDEMPTION_PROCEEDS = "redemption_proceeds"
    NOT_APPLICABLE = "not_applicable"
    SPOT_AT_SETTLEMENT = "spot_at_settlement"
    TWAP_7D_AT_SETTLEMENT = "twap_7d_at_settlement"
    UNSPECIFIED = "unspecified"


class Payee(Frozen):
    label: str
    address: SolanaAddress | None = None


class Obligation(Frozen):
    id: str
    title: str
    source_reference: str | None = Field(None, description="e.g. 'JIP-5'")
    status: ObligationStatus
    payee: Payee
    denomination: Denomination
    amount: Decimal = Field(gt=0, description="Denominated token units or USD")
    denomination_asset: Asset | None = Field(
        None, description="Source units for a redemption settled in a different asset"
    )
    settlement_asset: Asset
    pricing_rule: PricingRule = PricingRule.NOT_APPLICABLE
    due_at: UtcDatetime | None = None
    due_condition: str | None = Field(None, description="e.g. 'at vote approval'")
    executed_at: UtcDatetime | None = None
    execution_signature: str | None = None
    evidence_ids: tuple[str, ...] = Field(min_length=1)
    notes: tuple[str, ...] = ()

    @field_validator("amount", mode="before")
    @classmethod
    def _exact_amount(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("Payment amounts require exact decimal values")
        return value

    @model_validator(mode="after")
    def _consistent(self) -> Obligation:
        executed = self.status is ObligationStatus.EXECUTED
        if executed != (self.executed_at is not None):
            raise ValueError("executed_at is required for, and only for, executed obligations")
        if executed and not self.execution_signature:
            raise ValueError("executed obligations must cite the execution transaction")
        if self.denomination_asset is not None:
            if (
                self.denomination is not Denomination.TOKEN
                or self.denomination_asset == self.settlement_asset
                or self.pricing_rule is not PricingRule.REDEMPTION_PROCEEDS
            ):
                raise ValueError("A redemption needs distinct source and settlement assets")
        elif self.pricing_rule is PricingRule.REDEMPTION_PROCEEDS:
            raise ValueError("A redemption needs its denomination asset")
        if (
            self.denomination is Denomination.USD
            and self.pricing_rule is PricingRule.NOT_APPLICABLE
        ):
            raise ValueError("USD-denominated obligations need a pricing rule")
        if self.denomination is Denomination.TOKEN and self.pricing_rule not in (
            PricingRule.NOT_APPLICABLE,
            PricingRule.REDEMPTION_PROCEEDS,
        ):
            raise ValueError("token-denominated obligations have no pricing rule")
        return self

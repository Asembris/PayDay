"""A Jupiter ExactIn response and the read-only DEX terms it supports."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Annotated, Any, Literal, Never
from urllib.parse import urlencode, urlsplit

from pydantic import BeforeValidator, ConfigDict, Field, model_validator

from payday.contracts.common import (
    WRAPPED_SOL_MINT,
    Asset,
    Evidence,
    Frozen,
    SolanaAddress,
    SourceType,
    TokenAmount,
    UtcDatetime,
)
from payday.contracts.market import LiquidityQuote
from payday.money import div

QUOTE_PATH = "/swap/v1/quote"


def _raw(value: object) -> int:
    if type(value) is int:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        return int(value)
    raise ValueError("Expected integer base units")


BaseUnits = Annotated[int, BeforeValidator(_raw), Field(ge=0, lt=2**64)]
SlippageBps = Annotated[int, Field(strict=True, ge=0, le=10_000)]
Sha256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class JupiterQuoteRequest(Frozen):
    endpoint: str
    input_mint: SolanaAddress
    output_mint: SolanaAddress
    amount_raw: Annotated[int, Field(strict=True, gt=0, lt=2**64)]
    slippage_bps: SlippageBps
    swap_mode: Literal["ExactIn"] = "ExactIn"
    only_direct_routes: bool = False

    @model_validator(mode="after")
    def _endpoint(self) -> JupiterQuoteRequest:
        url = urlsplit(self.endpoint)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.path != QUOTE_PATH
            or self.endpoint != f"https://{url.netloc}{QUOTE_PATH}"
        ):
            raise ValueError(
                "Quote endpoint must be an HTTPS Jupiter quote URL without credentials"
            )
        if self.input_mint == self.output_mint:
            raise ValueError("DEX swap requires distinct mints")
        return self

    @property
    def url(self) -> str:
        params = {
            "inputMint": self.input_mint,
            "outputMint": self.output_mint,
            "amount": self.amount_raw,
            "slippageBps": self.slippage_bps,
            "swapMode": self.swap_mode,
        }
        if self.only_direct_routes:
            params["onlyDirectRoutes"] = "true"
        return f"{self.endpoint}?{urlencode(params)}"

    @property
    def digest(self) -> str:
        return sha256(f"GET {self.url}")


class DexSwapInfo(Frozen):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    amm_key: SolanaAddress = Field(validation_alias="ammKey")
    label: str | None = None
    input_mint: SolanaAddress = Field(validation_alias="inputMint")
    output_mint: SolanaAddress = Field(validation_alias="outputMint")
    input_raw: BaseUnits = Field(validation_alias="inAmount")
    output_raw: BaseUnits = Field(validation_alias="outAmount")
    fee_raw: BaseUnits | None = Field(None, validation_alias="feeAmount")
    fee_mint: SolanaAddress | None = Field(None, validation_alias="feeMint")


class DexRouteStep(Frozen):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    swap: DexSwapInfo = Field(validation_alias="swapInfo")
    percent: int | None = Field(None, ge=0, le=100)
    bps: SlippageBps | None = None


class DexPlatformFee(Frozen):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    amount_raw: BaseUnits = Field(validation_alias="amount")
    bps: SlippageBps = Field(validation_alias="feeBps")


class DexSwapQuote(LiquidityQuote):
    kind: Literal["dex_swap"] = "dex_swap"
    route: tuple[DexRouteStep, ...] = Field(min_length=1)
    platform_fee: DexPlatformFee | None
    settlement: Literal["atomic_on_success"] = "atomic_on_success"
    evidence_id: str = Field(min_length=1)
    expected_rate: Decimal = Field(gt=0, description="Expected output units per input unit")
    minimum_rate: Decimal = Field(ge=0, description="Minimum output units per input unit")

    @model_validator(mode="after")
    def _route_terms(self) -> DexSwapQuote:
        if self.input.raw <= 0 or self.route_hops != len(self.route):
            raise ValueError("DEX quote requires positive input and matching route steps")
        if (self.expected_rate, self.minimum_rate) != (
            div(self.output.ui, self.input.ui),
            div(self.min_output.ui, self.input.ui),
        ):
            raise ValueError("DEX rates do not reconcile with quoted amounts")
        return self


class _JupiterPayload(Frozen):
    model_config = ConfigDict(extra="ignore")

    input_mint: SolanaAddress = Field(validation_alias="inputMint")
    output_mint: SolanaAddress = Field(validation_alias="outputMint")
    input_raw: BaseUnits = Field(validation_alias="inAmount")
    output_raw: BaseUnits = Field(validation_alias="outAmount")
    minimum_raw: BaseUnits = Field(validation_alias="otherAmountThreshold")
    slippage_bps: SlippageBps = Field(validation_alias="slippageBps")
    swap_mode: Literal["ExactIn"] = Field(validation_alias="swapMode")
    context_slot: BaseUnits = Field(validation_alias="contextSlot")
    price_impact: Decimal = Field(ge=0, validation_alias="priceImpactPct")
    route: tuple[DexRouteStep, ...] = Field(min_length=1, validation_alias="routePlan")
    platform_fee: DexPlatformFee | None = Field(None, validation_alias="platformFee")


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate keys in Jupiter JSON")
        result[key] = value
    return result


def _invalid_constant(_value: str) -> Never:
    raise ValueError("Non-finite number in Jupiter JSON")


class JupiterQuoteCapture(Frozen):
    request: JupiterQuoteRequest
    request_sha256: Sha256
    response_json: str = Field(description="Complete UTF-8 JSON body as received")
    response_sha256: Sha256
    received_at: UtcDatetime

    @model_validator(mode="after")
    def _check_digests(self) -> JupiterQuoteCapture:
        if self.request_sha256 != self.request.digest:
            raise ValueError("Jupiter request integrity mismatch")
        if self.response_sha256 != sha256(self.response_json):
            raise ValueError("Jupiter response integrity mismatch")
        return self

    def _payload(self) -> _JupiterPayload:
        row = _JupiterPayload.model_validate(
            json.loads(
                self.response_json,
                parse_float=Decimal,
                object_pairs_hook=_unique_keys,
                parse_constant=_invalid_constant,
            )
        )
        request = self.request
        if (row.input_mint, row.output_mint, row.input_raw, row.slippage_bps) != (
            request.input_mint,
            request.output_mint,
            request.amount_raw,
            request.slippage_bps,
        ):
            raise ValueError("Jupiter quote does not match requested trade")
        if request.only_direct_routes and any(
            s.swap.input_mint != request.input_mint or s.swap.output_mint != request.output_mint
            for s in row.route
        ):
            raise ValueError("Indirect route returned for direct-only request")
        return row

    @property
    def context_slot(self) -> int:
        return self._payload().context_slot

    def project(self, source: Asset, target: Asset, ref: Evidence) -> DexSwapQuote:
        row = self._payload()
        if (source.mint or WRAPPED_SOL_MINT, target.mint or WRAPPED_SOL_MINT) != (
            row.input_mint,
            row.output_mint,
        ):
            raise ValueError("Quote assets do not match captured mints")
        source_amount = TokenAmount(asset=source, raw=row.input_raw)
        output = TokenAmount(asset=target, raw=row.output_raw)
        minimum = TokenAmount(asset=target, raw=row.minimum_raw)
        return DexSwapQuote(
            input=source_amount,
            output=output,
            min_output=minimum,
            expected_rate=div(output.ui, source_amount.ui),
            minimum_rate=div(minimum.ui, source_amount.ui),
            price_impact=row.price_impact,
            slippage_bps=row.slippage_bps,
            route_hops=len(row.route),
            route=row.route,
            platform_fee=row.platform_fee,
            context_slot=row.context_slot,
            observed_at=ref.observed_at,
            evidence_id=ref.id,
        )


class QuoteRead(Frozen):
    quote: DexSwapQuote
    evidence: Evidence
    capture: JupiterQuoteCapture
    checked_at: UtcDatetime
    max_age_seconds: int = Field(ge=0)
    fresh: bool

    @model_validator(mode="after")
    def _verify(self) -> QuoteRead:
        q, ref, capture = self.quote, self.evidence, self.capture
        if (
            ref.source_type != SourceType.LIQUIDITY_API
            or ref.use != "live"
            or ref.locator != capture.request.url
            or ref.content_sha256 != capture.response_sha256
            or ref.slot != q.context_slot
            or ref.retrieved_at != capture.received_at
            or capture.received_at > self.checked_at
        ):
            raise ValueError("Quote evidence does not match Jupiter capture")
        if q != capture.project(q.input.asset, q.output.asset, ref):
            raise ValueError("Typed quote does not match Jupiter response")
        if self.fresh != q.is_fresh(self.checked_at, self.max_age_seconds):
            raise ValueError("Quote freshness does not match observation")
        return self

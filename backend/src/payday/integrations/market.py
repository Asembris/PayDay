"""Current quotes and bounded historical observations are separate tools."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from typing import Any
from urllib.parse import urlencode

from pydantic import Field, model_validator

from payday.contracts import (
    Asset,
    Evidence,
    PriceObservation,
    PriceSource,
    SourceType,
    TokenAmount,
)
from payday.contracts.common import Frozen, UtcDatetime
from payday.contracts.conversion import HistoricalQuoteUnavailable
from payday.contracts.jupiter import (
    QUOTE_PATH,
    JupiterQuoteCapture,
    JupiterQuoteRequest,
    QuoteRead,
    sha256,
)
from payday.integrations.assets import ASSETS, WSOL, require_asset
from payday.integrations.provider import ProviderError, Providers, evidence
from payday.integrations.treasury import units
from payday.money import money_context, mul, to_decimal


class ExecutablePriceCross(Frozen):
    """Quote-implied USD valuation using a separately timestamped counter-asset USD mark."""

    read: QuoteRead
    counter_response_json: str
    counter_evidence: Evidence

    @model_validator(mode="after")
    def _basis(self) -> ExecutablePriceCross:
        ref = self.counter_evidence
        asset = self.read.quote.output.asset
        require_asset(asset)
        require_asset(self.read.quote.input.asset)
        row = json.loads(self.counter_response_json, parse_float=Decimal)[asset.coingecko_id]
        params = {
            "ids": asset.coingecko_id,
            "vs_currencies": "usd",
            "include_last_updated_at": "true",
        }
        if (
            ref.use != "live"
            or ref.source_type != SourceType.MARKET_API
            or ref.locator != "/simple/price?" + urlencode(params)
            or ref.content_sha256 != sha256(self.counter_response_json)
            or ref.observed_at > ref.retrieved_at
            or ref.observed_at != datetime.fromtimestamp(row["last_updated_at"], UTC)
            or to_decimal(row["usd"]) <= 0
            or self.read.capture.request.endpoint
            not in {"https://lite-api.jup.ag/swap/v1/quote", "https://api.jup.ag/swap/v1/quote"}
            or self.read.evidence.observed_at > self.read.capture.received_at
        ):
            raise ValueError("Invalid executable cross-price evidence")
        return self

    @property
    def usd(self) -> Decimal:
        row = json.loads(self.counter_response_json, parse_float=Decimal)[
            self.read.quote.output.asset.coingecko_id
        ]
        return mul(self.read.quote.expected_rate, to_decimal(row["usd"]))


class SpotMarket(Frozen):
    executable_cross: ExecutablePriceCross | None = None
    prices: tuple[PriceObservation, ...]
    volume_24h_usd: Decimal = Field(ge=0)
    onchain_volume_24h_usd: Decimal = Field(ge=0)
    jupiter_difference_bps: Decimal
    jupiter_vs_onchain_bps: Decimal
    evidence: tuple[Evidence, ...]


def block_time(api: Providers, slot: int) -> datetime:
    ts = api.rpc("getBlockTime", [slot])
    if type(ts) is not int:
        raise ProviderError("No block time for observation")
    return datetime.fromtimestamp(ts, UTC)


def spot(api: Providers, asset: Asset, *, quote_valuation: bool = False) -> SpotMarket:
    require_asset(asset)
    coin = str(asset.coingecko_id)
    mint = asset.mint or WSOL
    params = {
        "ids": coin,
        "vs_currencies": "usd",
        "include_last_updated_at": "true",
        "include_24hr_vol": "true",
    }
    aggregate = api.coingecko("/simple/price", **params)[coin]
    cg = evidence(
        SourceType.MARKET_API,
        "/simple/price?" + urlencode(params),
        "CoinGecko aggregate USD and rolling 24h volume",
        datetime.fromtimestamp(aggregate["last_updated_at"], UTC),
    )
    path = f"/onchain/simple/networks/solana/token_price/{mint}"
    chain = api.coingecko(path, include_24hr_vol="true")["data"]["attributes"]
    onchain = evidence(
        SourceType.MARKET_API,
        path + "?include_24hr_vol=true",
        "CoinGecko on-chain USD and rolling 24h volume at retrieval",
        datetime.now(UTC),
    )
    basis = None
    if quote_valuation:
        counter = ASSETS["JitoSOL"] if asset == ASSETS["USDC"] else ASSETS["USDC"]
        usd_params = {
            "ids": str(counter.coingecko_id),
            "vs_currencies": "usd",
            "include_last_updated_at": "true",
        }
        rows = api.coingecko("/simple/price", **usd_params)
        body = json.dumps(rows, default=str, sort_keys=True, separators=(",", ":"))
        ref = evidence(
            SourceType.MARKET_API,
            "/simple/price?" + urlencode(usd_params),
            f"CoinGecko USD mark for {asset.symbol} Jupiter quote counter-asset",
            datetime.fromtimestamp(rows[counter.coingecko_id]["last_updated_at"], UTC),
            content_sha256=sha256(body),
        )
        read = consistent_quote(api, asset, counter, 10**asset.decimals, 0, 60)
        basis = ExecutablePriceCross(read=read, counter_response_json=body, counter_evidence=ref)
        cross = evidence(
            SourceType.MARKET_API,
            read.capture.request.url,
            "Quote-implied USD at the Jupiter context slot using a CoinGecko counter-asset mark",
            read.evidence.observed_at,
            read.quote.context_slot,
            content_sha256=read.capture.response_sha256,
            retrieved_at=read.capture.received_at,
        ).model_copy(update={"derived_from": (read.evidence.id, ref.id)})
        jupiter_usd = basis.usd
    else:
        jup = api.jupiter("/price/v3", ids=mint)[mint]
        slot = units(jup["blockId"])
        cross = evidence(
            SourceType.MARKET_API,
            "/price/v3?ids=" + mint,
            "Jupiter price v3 USD at block",
            block_time(api, slot),
            slot,
        )
        jupiter_usd = to_decimal(jup["usdPrice"])
    observations = tuple(
        PriceObservation(
            asset=asset,
            usd_price=to_decimal(price),
            observed_at=ev.observed_at,
            source=source,
            evidence_id=ev.id,
        )
        for price, ev, source in [
            (aggregate["usd"], cg, PriceSource.COINGECKO),
            (chain["token_prices"][mint], onchain, PriceSource.COINGECKO_ONCHAIN),
            (jupiter_usd, cross, PriceSource.JUPITER),
        ]
    )
    with localcontext(money_context()):
        difference = (observations[2].usd_price / observations[0].usd_price - 1) * 10_000
        onchain_difference = (observations[2].usd_price / observations[1].usd_price - 1) * 10_000
    return SpotMarket(
        executable_cross=basis,
        prices=observations,
        volume_24h_usd=to_decimal(aggregate["usd_24h_vol"]),
        onchain_volume_24h_usd=to_decimal(chain["h24_volume_usd"][mint]),
        jupiter_difference_bps=difference,
        jupiter_vs_onchain_bps=onchain_difference,
        evidence=(cg, onchain, cross),
    )


class Sample(Frozen):
    unix_ms: int
    usd: Decimal = Field(ge=0)


class HistoricalMarket(Frozen):
    asset: Asset
    as_of: UtcDatetime
    prices: tuple[Sample, ...]
    volumes_24h: tuple[Sample, ...]
    twap_7d_usd: Decimal
    evidence: Evidence


WEEK = 604800
HOUR_MS = 3600000


def _samples(rows: list[list[Any]], start: int, end: int) -> tuple[Sample, ...]:
    samples: dict[int, Decimal] = {}
    for stamp, value in rows:
        t = units(stamp)
        if start <= t <= end:
            price = to_decimal(value)
            if t in samples and samples[t] != price:
                raise ProviderError("Conflicting historical samples")
            samples[t] = price
    return tuple(Sample(unix_ms=t, usd=samples[t]) for t in sorted(samples))


def window_twap(prices: tuple[Sample, ...], lower: int, upper: int) -> Decimal:
    if (
        not prices
        or prices[0].unix_ms > lower
        or (len(prices) > 1 and prices[1].unix_ms <= lower)
        or upper - lower != WEEK * 1000
    ):
        raise ProviderError("Historical series lacks opening coverage")
    with localcontext(money_context()):
        weighted = Decimal(0)
        for i, p in enumerate(prices):
            stop = prices[i + 1].unix_ms if i + 1 < len(prices) else upper
            if (
                stop < p.unix_ms
                or (i + 1 < len(prices) and stop == p.unix_ms)
                or stop - p.unix_ms > HOUR_MS * 3 // 2
                or p.usd <= 0
            ):
                raise ProviderError("Missing hourly price coverage")
            weighted += p.usd * (stop - max(lower, p.unix_ms))
        return weighted / (upper - lower)


def historical_market(api: Providers, asset: Asset, as_of: datetime) -> HistoricalMarket:
    require_asset(asset)
    if as_of.tzinfo is None or as_of > datetime.now(UTC):
        raise ValueError("Historical cutoff must be timezone-aware and in the past")
    # The archive accepts whole seconds. Never round a request up into the future.
    delta = as_of - datetime(1970, 1, 1, tzinfo=UTC)
    end = delta.days * 86400 + delta.seconds
    start = end - WEEK
    params = {"vs_currency": "usd", "from": str(start - 7200), "to": str(end), "interval": "hourly"}
    path = f"/coins/{asset.coingecko_id}/market_chart/range"
    data = api.coingecko(path, **params)
    lower, upper = start * 1000, end * 1000
    samples = _samples(data["prices"], lower - 2 * HOUR_MS, upper)
    before = [p for p in samples if p.unix_ms <= lower]
    if not before:
        raise ProviderError("Historical series lacks opening coverage")
    prices = (before[-1], *(p for p in samples if p.unix_ms > lower))
    twap = window_twap(prices, lower, upper)
    volumes = _samples(data["total_volumes"], lower, upper)
    if not volumes:
        raise ProviderError("Missing historical volume")
    cutoff = datetime.fromtimestamp(end, UTC)
    ref = evidence(
        SourceType.MARKET_API,
        path + "?" + urlencode(params),
        "CoinGecko hourly USD archive; left-held time-weighted prices and rolling 24h USD volume",
        cutoff,
        use="archive",
    )
    return HistoricalMarket(
        asset=asset,
        as_of=cutoff,
        prices=prices,
        volumes_24h=volumes,
        twap_7d_usd=twap,
        evidence=ref,
    )


def historical_quote(
    source: Asset, target: Asset, raw: int, as_of: datetime, slippage_bps: int | None = None
) -> HistoricalQuoteUnavailable:
    """The supported historical providers have no archived executable quote endpoint."""
    require_asset(source)
    require_asset(target)
    if as_of.tzinfo is None or as_of > datetime.now(UTC):
        raise ValueError("Historical cutoff must be timezone-aware and in the past")
    if (source.mint or WSOL) == (target.mint or WSOL) or not 0 < raw < 2**64:
        raise ValueError("Invalid historical ExactIn request")
    return HistoricalQuoteUnavailable(
        input=TokenAmount(asset=source, raw=raw),
        output_asset=target,
        as_of=as_of,
        slippage_bps=slippage_bps,
    )


def quote(
    api: Providers,
    source: Asset,
    target: Asset,
    raw: int,
    slippage_bps: int,
    max_age_seconds: int = 60,
    *,
    only_direct_routes: bool = False,
) -> QuoteRead:
    require_asset(source)
    require_asset(target)
    src, dst = source.mint or WSOL, target.mint or WSOL
    if src == dst or not 0 < raw < 2**64 or not 0 <= slippage_bps <= 10_000 or max_age_seconds < 0:
        raise ValueError("Invalid ExactIn quote request")
    try:
        request = JupiterQuoteRequest(
            only_direct_routes=only_direct_routes,
            endpoint=api.settings.jupiter_base_url.rstrip("/") + QUOTE_PATH,
            input_mint=src,
            output_mint=dst,
            amount_raw=raw,
            slippage_bps=slippage_bps,
        )
    except ValueError:
        raise ProviderError("Invalid Jupiter endpoint or request configuration") from None
    body, received_at = api.jupiter_quote(request)
    capture = JupiterQuoteCapture(
        request=request,
        request_sha256=request.digest,
        response_json=body,
        response_sha256=sha256(body),
        received_at=received_at,
    )
    try:
        slot = capture.context_slot
    except ValueError:
        raise ProviderError("Jupiter response does not match the ExactIn request") from None
    observed = block_time(api, slot)
    ref = evidence(
        SourceType.LIQUIDITY_API,
        request.url,
        "Jupiter ExactIn route at context slot",
        observed,
        slot,
        content_sha256=capture.response_sha256,
        retrieved_at=received_at,
    )
    try:
        q = capture.project(source, target, ref)
    except ValueError:
        raise ProviderError(
            "Jupiter response has inconsistent quote amounts or route terms"
        ) from None
    now = datetime.now(UTC)
    return QuoteRead(
        quote=q,
        evidence=ref,
        capture=capture,
        checked_at=now,
        max_age_seconds=max_age_seconds,
        fresh=q.is_fresh(now, max_age_seconds),
    )


def consistent_quote(
    api: Providers,
    source: Asset,
    target: Asset,
    raw: int,
    slippage_bps: int,
    max_age_seconds: int,
    *,
    only_direct_routes: bool = False,
) -> QuoteRead:
    """Recapture instead of adjusting timestamps when the bank clock leads the response."""
    for attempt in range(4):
        read = quote(
            api,
            source,
            target,
            raw,
            slippage_bps,
            max_age_seconds,
            only_direct_routes=only_direct_routes,
        )
        if read.quote.observed_at <= read.capture.received_at and read.fresh:
            return read
        if attempt < 3:
            api.sleep((0.45, 1.25, 2.75)[attempt])
    raise ProviderError("Unable to capture a fresh quote with a consistent bank timestamp")

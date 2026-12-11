"""Current quotes and bounded historical observations are separate tools."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, localcontext
from typing import Any
from urllib.parse import urlencode

from pydantic import Field

from payday.contracts import (
    Asset,
    Evidence,
    LiquidityQuote,
    PriceObservation,
    PriceSource,
    SourceType,
    TokenAmount,
)
from payday.contracts.common import Frozen, UtcDatetime
from payday.integrations.assets import WSOL
from payday.integrations.provider import ProviderError, Providers, evidence
from payday.integrations.treasury import units
from payday.money import money_context, to_decimal


class SpotMarket(Frozen):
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


def spot(api: Providers, asset: Asset) -> SpotMarket:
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
    jup = api.jupiter("/price/v3", ids=mint)[mint]
    slot = units(jup["blockId"])
    cross = evidence(
        SourceType.MARKET_API,
        "/price/v3?ids=" + mint,
        "Jupiter price v3 USD at block",
        block_time(api, slot),
        slot,
    )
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
            (jup["usdPrice"], cross, PriceSource.JUPITER),
        ]
    )
    with localcontext(money_context()):
        difference = (observations[2].usd_price / observations[0].usd_price - 1) * 10_000
        onchain_difference = (observations[2].usd_price / observations[1].usd_price - 1) * 10_000
    return SpotMarket(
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


def historical_market(api: Providers, asset: Asset, as_of: datetime) -> HistoricalMarket:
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
    with localcontext(money_context()):
        weighted = Decimal(0)
        for i, p in enumerate(prices):
            stop = prices[i + 1].unix_ms if i + 1 < len(prices) else upper
            if stop - p.unix_ms > HOUR_MS * 3 // 2 or p.usd <= 0:
                raise ProviderError("Missing hourly price coverage")
            weighted += p.usd * (stop - max(lower, p.unix_ms))
        twap = weighted / (upper - lower)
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


class QuoteRead(Frozen):
    quote: LiquidityQuote
    evidence: Evidence
    checked_at: UtcDatetime
    max_age_seconds: int
    fresh: bool


def quote(
    api: Providers,
    source: Asset,
    target: Asset,
    raw: int,
    slippage_bps: int,
    max_age_seconds: int = 60,
) -> QuoteRead:
    src, dst = source.mint or WSOL, target.mint or WSOL
    if src == dst or not 0 < raw < 2**64 or not 0 <= slippage_bps <= 10_000 or max_age_seconds < 0:
        raise ValueError("Invalid ExactIn quote request")
    params = {
        "inputMint": src,
        "outputMint": dst,
        "amount": str(raw),
        "slippageBps": str(slippage_bps),
        "swapMode": "ExactIn",
    }
    row = api.jupiter("/swap/v1/quote", **params)
    if (
        row["inputMint"],
        row["outputMint"],
        units(row["inAmount"]),
        row["slippageBps"],
        row["swapMode"],
    ) != (src, dst, raw, slippage_bps, "ExactIn"):
        raise ProviderError("Quote does not match requested trade")
    slot = units(row["contextSlot"])
    observed = block_time(api, slot)
    ref = evidence(
        SourceType.LIQUIDITY_API,
        "/swap/v1/quote?" + urlencode(params),
        "Jupiter ExactIn route at context slot",
        observed,
        slot,
    )
    q = LiquidityQuote(
        input=TokenAmount(asset=source, raw=raw),
        output=TokenAmount(asset=target, raw=units(row["outAmount"])),
        min_output=TokenAmount(asset=target, raw=units(row["otherAmountThreshold"])),
        price_impact=to_decimal(row["priceImpactPct"]),
        slippage_bps=slippage_bps,
        route_hops=len(row["routePlan"]),
        context_slot=slot,
        observed_at=observed,
        evidence_id=ref.id,
    )
    now = datetime.now(UTC)
    return QuoteRead(
        quote=q,
        evidence=ref,
        checked_at=now,
        max_age_seconds=max_age_seconds,
        fresh=q.is_fresh(now, max_age_seconds),
    )

"""CoinGecko market observations used for valuation, sizing and policy limits."""

from datetime import UTC, datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from urllib.parse import parse_qs, urlsplit

from pydantic import Field, model_validator

from payday.contracts import (
    Asset,
    CaseInputs,
    Evidence,
    PriceSource,
    SourceType,
    TokenAmount,
    TreasuryPolicy,
)
from payday.contracts.common import Frozen, SolanaAddress, UtcDatetime
from payday.contracts.jupiter import QuoteRead
from payday.integrations.assets import WSOL, require_asset
from payday.integrations.market import (
    WEEK,
    HistoricalMarket,
    SpotMarket,
    historical_market,
    quote,
    spot,
    window_twap,
)
from payday.integrations.provider import ProviderError, Providers, evidence
from payday.money import money_context, to_decimal


class FundingMarket(Frozen):
    asset: Asset
    current: SpotMarket
    history: HistoricalMarket
    pool_address: SolanaAddress
    pool_reserve_usd: Decimal = Field(gt=0)
    pool_evidence: Evidence

    @model_validator(mode="after")
    def _match(self) -> "FundingMarket":
        require_asset(self.asset)
        prices = self.current.prices
        if (
            self.asset != self.history.asset
            or len(prices) != 3
            or {p.source for p in prices} != set(PriceSource)
            or any(p.asset != self.asset for p in prices)
            or self.history.twap_7d_usd <= 0
        ):
            raise ValueError("Mismatched market or missing price series")
        refs = {r.id: r for r in self.current.evidence}
        if any(
            p.evidence_id not in refs or refs[p.evidence_id].observed_at != p.observed_at
            for p in prices
        ):
            raise ValueError("Price provenance mismatch")
        if (
            any(r.use != "live" for r in (*refs.values(), self.pool_evidence))
            or self.history.evidence.use != "archive"
        ):
            raise ValueError("Market observations require live reads and a bounded archive")
        mint = self.asset.mint or WSOL
        paths = {
            PriceSource.COINGECKO: ("/simple/price", "ids", self.asset.coingecko_id),
            PriceSource.COINGECKO_ONCHAIN: (
                f"/onchain/simple/networks/solana/token_price/{mint}",
                "include_24hr_vol",
                "true",
            ),
            PriceSource.JUPITER: ("/price/v3", "ids", mint),
        }
        for p in prices:
            locator = urlsplit(refs[p.evidence_id].locator or "")
            path, key, expected = paths[p.source]
            if locator.path != path or parse_qs(locator.query).get(key) != [expected]:
                raise ValueError("Market evidence locator does not identify the priced asset")
        archive = urlsplit(self.history.evidence.locator or "")
        if archive.path != f"/coins/{self.asset.coingecko_id}/market_chart/range" or parse_qs(
            archive.query
        ).get("to") != [str(int(self.history.as_of.timestamp()))]:
            raise ValueError("TWAP archive does not identify this asset and cutoff")
        if (
            self.pool_evidence.locator != f"/onchain/networks/solana/tokens/{mint}/pools"
            or self.pool_evidence.description
            != f"CoinGecko observed pool {self.pool_address} total reserve USD {self.pool_reserve_usd}"
            or self.history.as_of != self.history.evidence.observed_at
            or any(r.source_type != SourceType.MARKET_API for r in self.refs)
        ):
            raise ValueError("Market series or pool evidence mismatch")
        upper = int(self.history.as_of.timestamp()) * 1000
        lower = upper - WEEK * 1000
        if not self.history.volumes_24h or any(
            not lower <= sample.unix_ms <= upper for sample in self.history.volumes_24h
        ):
            raise ValueError("Historical volume outside the observation window")
        if window_twap(self.history.prices, lower, upper) != self.history.twap_7d_usd:
            raise ValueError("Seven-day TWAP does not match the bounded price series")
        return self

    @property
    def refs(self) -> tuple[Evidence, ...]:
        return (*self.current.evidence, self.history.evidence, self.pool_evidence)

    @property
    def spot_usd(self) -> Decimal:
        return next(p.usd_price for p in self.current.prices if p.source is PriceSource.COINGECKO)

    @property
    def low(self) -> Decimal:
        return min(self.history.twap_7d_usd, *(p.usd_price for p in self.current.prices))

    @property
    def high(self) -> Decimal:
        return max(self.history.twap_7d_usd, *(p.usd_price for p in self.current.prices))

    def check(self, cutoff: UtcDatetime, policy: TreasuryPolicy) -> str | None:
        if any(
            r.retrieved_at > cutoff
            or not 0
            <= (cutoff - r.observed_at).total_seconds()
            <= policy.max_observation_age_seconds
            for r in self.refs
        ):
            return "stale or future market evidence"
        if self.high > self.low * (1 + policy.max_market_deviation):
            return "spot, on-chain, Jupiter and seven-day TWAP exceed deviation limit"
        return None

    def capacity(self, policy: TreasuryPolicy) -> Decimal:
        with localcontext(money_context()):
            return min(
                min(self.current.volume_24h_usd, self.current.onchain_volume_24h_usd)
                * policy.max_daily_volume_share,
                self.pool_reserve_usd * policy.max_pool_reserve_share,
            )


def capture_market(api: Providers, asset: Asset) -> FundingMarket:
    current = spot(api, asset)
    history = historical_market(api, asset, datetime.now(UTC))
    mint = asset.mint or WSOL
    path = f"/onchain/networks/solana/tokens/{mint}/pools"
    pools = api.coingecko(path)["data"]
    eligible = []
    for row in pools:
        tokens = {row["relationships"][k]["data"]["id"] for k in ("base_token", "quote_token")}
        if f"solana_{mint}" in tokens and row["attributes"].get("reserve_in_usd"):
            eligible.append(
                (to_decimal(row["attributes"]["reserve_in_usd"]), str(row["attributes"]["address"]))
            )
    if not eligible or max(eligible)[0] <= 0:
        raise ProviderError("No observed pool reserves for verified mint")
    reserve, address = max(eligible)
    ref = evidence(
        SourceType.MARKET_API,
        path,
        f"CoinGecko observed pool {address} total reserve USD {reserve}",
        datetime.now(UTC),
    )
    return FundingMarket(
        asset=asset,
        current=current,
        history=history,
        pool_address=address,
        pool_reserve_usd=reserve,
        pool_evidence=ref,
    )


def size_quote(
    source: FundingMarket, target: FundingMarket, missing_raw: int, slippage_bps: int
) -> int:
    """Round a conservative price-based request up. Only the returned quote establishes proceeds."""
    if missing_raw <= 0 or not 0 <= slippage_bps < 10000:
        raise ValueError("Invalid funding quote size")
    raw = (
        Fraction(missing_raw * 10**source.asset.decimals, 10**target.asset.decimals)
        * Fraction(target.high)
        / Fraction(source.low)
        * Fraction(10000, 10000 - slippage_bps)
    )
    return -(-raw.numerator // raw.denominator)


def funding_quotes(
    api: Providers,
    target: FundingMarket,
    gap: TokenAmount,
    sources: tuple[tuple[FundingMarket, TokenAmount], ...],
    policy: TreasuryPolicy,
) -> tuple[QuoteRead, ...]:
    """Capture bounded full, split and capacity-limited alternatives for a residual payment.

    Caller supplies uncommitted source balances. The portfolio search rechecks cumulative
    limits over the original inventory and can combine independently captured routes.
    """
    if gap.asset != target.asset or gap.raw <= 0 or not sources:
        raise ValueError("Expected a positive residual in the settlement asset and funding sources")
    seen = set()
    requests = []
    with localcontext(money_context()):
        for src, available in sources:
            if src.asset in seen or src.asset != available.asset or src.asset == target.asset:
                raise ValueError("Expected distinct verified funding sources")
            seen.add(src.asset)
            cap = min(
                int(available.raw * policy.max_share_of_holding_sold),
                int(Fraction(src.capacity(policy)) * 10**src.asset.decimals / Fraction(src.high)),
            )
            # Full payment and an even split, each clipped to the source's supported capacity.
            split = (gap.raw + len(sources) - 1) // len(sources)
            for raw in sorted(
                {
                    min(cap, size_quote(src, target, n, policy.max_slippage_bps))
                    for n in (gap.raw, split)
                },
                reverse=True,
            ):
                if raw:
                    requests.append((src.asset, raw))
    if len(requests) > 12:
        raise ValueError("Funding quote request bound exceeded")
    return tuple(
        quote(api, asset, target.asset, raw, policy.max_slippage_bps, policy.max_quote_age_seconds)
        for asset, raw in requests
    )


class FundingInputs(Frozen):
    inputs: CaseInputs
    markets: tuple[FundingMarket, ...]
    quotes: tuple[QuoteRead, ...]
    policy: TreasuryPolicy

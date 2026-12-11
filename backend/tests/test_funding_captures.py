from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from payday.contracts import CaseMode, Denomination, LegAction, PricingRule, Readiness
from payday.funding import amount, evaluate
from payday.funding_demo import CAPTURE, FundingExample
from payday.funding_market import size_quote

EXAMPLE = FundingExample.model_validate_json(CAPTURE.read_bytes())
INPUTS, POLICY = EXAMPLE.inputs, EXAMPLE.policy
TARGET = INPUTS.obligations[0].settlement_asset


def run(inputs=INPUTS, policy=POLICY, quotes=EXAMPLE.quotes, markets=EXAMPLE.markets):
    return evaluate(inputs, CaseMode.LIVE, policy, markets=markets, quotes=quotes)


def test_real_capture_single_and_multi_source_routes():
    plan = run()
    assert plan.readiness == Readiness.READY_WITH_SWAP
    assert plan.legs[0].source == amount(TARGET, 4_000_000)
    assert len(plan.legs) == 2 and plan.fee_budget_lamports == 200_000
    o = INPUTS.obligations[0].model_copy(update={"amount": Decimal(146)})
    larger = run(inputs=INPUTS.model_copy(update={"obligations": (o,)}))
    swaps = [leg for leg in larger.legs if leg.action == LegAction.SWAP]
    assert larger.readiness == Readiness.READY_WITH_SWAP
    assert len({leg.source.asset for leg in swaps}) == 2
    assert sum(leg.min_output.raw for leg in larger.legs) >= 146_000_000
    assert larger.fee_budget_lamports == 300_000
    assert (
        run(quotes=EXAMPLE.quotes[::-1], markets=EXAMPLE.markets[::-1]).model_dump_json()
        == plan.model_dump_json()
    )


def test_coingecko_volume_and_pool_caps_change_selection():
    original = run()
    assert original.legs[-1].source.asset.symbol == "JitoSOL"
    for limit in ("max_daily_volume_share", "max_pool_reserve_share"):
        limited = run(policy=POLICY.model_copy(update={limit: Decimal("0.00001")}))
        assert limited.readiness == Readiness.READY_WITH_SWAP
        assert limited.legs[-1].source.asset.symbol == "SOL"
        assert any("JitoSOL volume/pool cap" in f.detail for f in limited.findings)
        denied = run(policy=POLICY.model_copy(update={limit: Decimal("0.00000000001")}))
        assert denied.readiness == Readiness.AT_RISK and denied.shortfalls == (
            amount(TARGET, 96_000_000),
        )
    spread = run(policy=POLICY.model_copy(update={"max_market_deviation": Decimal("0.001")}))
    assert spread.readiness == Readiness.UNDETERMINED
    assert any("seven-day TWAP" in f.detail for f in spread.findings)


def test_quote_capture_integrity_freshness_and_isolation():
    r = EXAMPLE.quotes[0]
    bad = r.model_copy(
        update={
            "capture": r.capture.model_copy(update={"response_json": r.capture.response_json + " "})
        }
    )
    assert run(quotes=(bad,)).readiness == Readiness.UNDETERMINED
    stale = INPUTS.model_copy(
        update={"as_of": INPUTS.as_of + timedelta(seconds=POLICY.max_quote_age_seconds + 1)}
    )
    assert run(inputs=stale).readiness == Readiness.UNDETERMINED
    with pytest.raises(ValueError, match="Replay"):
        evaluate(INPUTS, CaseMode.REPLAY, POLICY, quotes=(r,))
    assert run(markets=()).readiness == Readiness.UNDETERMINED
    assert (
        run(policy=POLICY.model_copy(update={"max_slippage_bps": 0})).readiness == Readiness.AT_RISK
    )
    assert (
        run(
            policy=POLICY.model_copy(update={"max_price_impact": Decimal(0)}), quotes=(r,)
        ).readiness
        == Readiness.AT_RISK
    )


def test_minimum_output_and_overlapping_pools_constrain_combinations():
    r = EXAMPLE.quotes[0]
    bill = INPUTS.obligations[0].model_copy(update={"amount": (r.quote.output.ui + 4)})
    residual = run(inputs=INPUTS.model_copy(update={"obligations": (bill,)}), quotes=(r,))
    assert residual.shortfalls == (amount(TARGET, r.quote.output.raw - r.quote.min_output.raw),)
    repeated = run(quotes=(EXAMPLE.quotes[1],) * 2)
    assert repeated.shortfalls
    assert any("overlapping route" in f.detail for f in repeated.findings)


@given(
    usd_cents=st.integers(1, 100_000),
    rule=st.sampled_from([PricingRule.SPOT_AT_SETTLEMENT, PricingRule.TWAP_7D_AT_SETTLEMENT]),
)
@settings(max_examples=35, deadline=None)
def test_buffered_fixing_and_quote_sizes_round_up(usd_cents, rule):
    market = next(m for m in EXAMPLE.markets if m.asset == TARGET)
    source = EXAMPLE.markets[0]
    o = INPUTS.obligations[0].model_copy(
        update={
            "denomination": Denomination.USD,
            "pricing_rule": rule,
            "due_at": INPUTS.as_of,
            "amount": Decimal(usd_cents) / 100,
        }
    )
    plan = run(inputs=INPUTS.model_copy(update={"obligations": (o,)}), quotes=())
    price = (
        market.spot_usd if rule == PricingRule.SPOT_AT_SETTLEMENT else market.history.twap_7d_usd
    )
    exact = Fraction(usd_cents, 100) * Fraction(11, 10) * 10**TARGET.decimals / Fraction(price)
    raw = plan.requirements[0].raw
    assert raw - 1 < exact <= raw
    sized = size_quote(source, market, raw, 50)
    fair = (
        Fraction(raw * 10**source.asset.decimals, 10**TARGET.decimals)
        * Fraction(market.high)
        / Fraction(source.low)
        * Fraction(10000, 9950)
    )
    assert sized - 1 < fair <= sized


@given(share=st.integers(1, 10**7), reserve=st.integers(0, 12245570205814))
@settings(max_examples=35, deadline=None)
def test_every_selected_sale_obeys_aggregate_policy(share, reserve):
    sol = EXAMPLE.markets[0].asset
    policy = POLICY.model_copy(
        update={
            "max_share_of_holding_sold": Decimal(share) / 10**9,
            "reserves": (amount(sol, reserve),),
        }
    )
    plan = run(policy=policy)
    available = {v.asset: v.raw for v in plan.available}
    for asset, raw in available.items():
        spent = sum(leg.source.raw for leg in plan.legs if leg.source.asset == asset)
        sold = sum(
            leg.source.raw
            for leg in plan.legs
            if leg.source.asset == asset and leg.action == LegAction.SWAP
        )
        assert sold <= raw * policy.max_share_of_holding_sold
        if plan.readiness == Readiness.READY_WITH_SWAP:
            assert spent + (reserve + plan.fee_budget_lamports if asset == sol else 0) <= raw
            assert (
                sum(leg.min_output.raw for leg in plan.legs if leg.min_output.asset == TARGET)
                >= 100_000_000
            )


def test_usd_reserve_and_future_fixing_fail_closed():
    policy = POLICY.model_copy(update={"min_post_payment_reserve_usd": Decimal("1e20")})
    result = run(policy=policy)
    assert result.readiness not in (Readiness.READY_WITH_SWAP, Readiness.READY)
    assert any("post-payment USD" in f.detail for f in result.findings)
    future_usd = INPUTS.obligations[0].model_copy(
        update={"denomination": Denomination.USD, "pricing_rule": PricingRule.SPOT_AT_SETTLEMENT}
    )
    missing = run(inputs=INPUTS.model_copy(update={"obligations": (future_usd,)}))
    assert missing.readiness == Readiness.UNDETERMINED and not missing.requirements


def test_mislabeled_market_and_future_twap_samples_fail_closed():
    market = EXAMPLE.markets[0]
    ref = market.current.evidence[0].model_copy(update={"locator": "/simple/price?ids=wrong"})
    bad_spot = market.current.model_copy(update={"evidence": (ref, *market.current.evidence[1:])})
    with pytest.raises(ValueError, match="locator"):
        run(markets=(market.model_copy(update={"current": bad_spot}),))
    sample = market.history.prices[-1].model_copy(
        update={"unix_ms": int(INPUTS.as_of.timestamp() + 86400) * 1000}
    )
    history = market.history.model_copy(update={"prices": (*market.history.prices, sample)})
    from payday.integrations.provider import ProviderError

    with pytest.raises(ProviderError, match="coverage"):
        run(markets=(market.model_copy(update={"history": history}),))

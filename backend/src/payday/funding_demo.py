"""Capture or reproduce the hypothetical USDC payment using the real Jito treasury."""

import argparse
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from payday.captures import capture_directory
from payday.config import REPO_ROOT, get_settings
from payday.contracts import (
    Asset,
    CaseInputs,
    CaseMode,
    Denomination,
    Evidence,
    Obligation,
    ObligationStatus,
    Payee,
    SourceType,
    TreasuryPolicy,
)
from payday.funding import amount, evaluate
from payday.funding_market import FundingInputs as FundingExample
from payday.funding_market import capture_market, funding_quotes
from payday.integrations.assets import ASSETS, SOL
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.integrations.tiprouter import TREASURY
from payday.integrations.treasury import inventory

CAPTURE = REPO_ROOT / "data" / "funding" / "hypothetical-usdc.json"


def capture(
    api: Providers,
    *,
    sources: tuple[Asset, ...] = (SOL, ASSETS["JitoSOL"]),
    policy: TreasuryPolicy | None = None,
    quote_cushion_raw: int = 0,
    quote_valuation: bool = False,
    direct_sources: frozenset[Asset] = frozenset(),
) -> FundingExample:
    inv = inventory(api, TREASURY)
    target = ASSETS["USDC"]
    units = 100 * 10**target.decimals
    gap = units - sum(h.amount.raw for h in inv.snapshot.holdings if h.amount.asset == target)
    if gap <= 0:
        raise ValueError("Scenario no longer needs conversion")
    policy = policy or TreasuryPolicy(id="hypothetical-payment-v1")
    markets = {
        a: capture_market(api, a, quote_valuation=True)
        if quote_valuation
        else capture_market(api, a)
        for a in (*sources, target)
    }
    captured = funding_quotes(
        api,
        markets[target],
        amount(target, gap + quote_cushion_raw),
        tuple(
            (
                markets[src],
                amount(
                    src, sum(h.amount.raw for h in inv.snapshot.holdings if h.amount.asset == src)
                ),
            )
            for src in sources
        ),
        policy,
        direct_sources=direct_sources,
        require_consistent_time=quote_valuation,
    )
    cutoff = datetime.now(UTC)
    ref = Evidence(
        id="hypothetical.usdc.payment",
        source_type=SourceType.DERIVED,
        description="Hypothetical 100 USDC payment for this funding demonstration",
        derived_from=(inv.evidence[0].id,),
        observed_at=cutoff,
        retrieved_at=cutoff,
    )
    # Public JIP-20 beneficiary serves solely as the hypothetical recipient.
    obligation = Obligation(
        id="hypothetical-usdc",
        title="Hypothetical 100 USDC payment",
        status=ObligationStatus.HYPOTHETICAL,
        amount=Decimal(100),
        denomination=Denomination.TOKEN,
        settlement_asset=target,
        payee=Payee(
            label="Hypothetical recipient", address="BuxGAw2bxBAWUynBQvjvSetB98nJtaY4yTDs3BSMXGGg"
        ),
        due_at=cutoff + timedelta(hours=1),
        evidence_ids=(ref.id,),
    )
    inputs = CaseInputs(
        as_of=cutoff,
        treasury=inv.snapshot,
        evidence=(*inv.evidence, ref),
        obligations=(obligation,),
    )
    return FundingExample(
        inputs=inputs, policy=policy, markets=tuple(markets.values()), quotes=tuple(captured)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    if args.capture:
        with make_client() as client:
            example = capture(Providers(client, get_settings()))
        (capture_directory() / "funding.json").write_text(
            example.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
    else:
        example = FundingExample.model_validate_json(CAPTURE.read_bytes())
    plan = evaluate(
        example.inputs,
        CaseMode.LIVE,
        example.policy,
        markets=example.markets,
        quotes=example.quotes,
    )
    print(plan.model_dump_json(indent=2))


if __name__ == "__main__":
    main()

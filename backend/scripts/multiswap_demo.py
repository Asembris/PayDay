"""Hypothetical two-recipient USDC payment using two separately capped real treasury assets."""

import argparse
import json
from decimal import Decimal
from pathlib import Path

from payday.captures import capture_directory
from payday.cases import load_cases
from payday.config import REPO_ROOT, get_settings
from payday.contracts import (
    CaseMode,
    Evidence,
    LegAction,
    Payee,
    SourceType,
    TokenAmount,
    TreasuryPolicy,
)
from payday.funding import evaluate
from payday.funding_demo import capture
from payday.funding_market import FundingInputs
from payday.integrations.assets import ASSETS, SOL
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.simulation import simulate
from payday.simulation_demo import Scenario, verify_scenario
from payday.transaction_tools import prepare


def capture_portfolio(dest):
    policy = TreasuryPolicy(
        id="hypothetical-two-sources-two-payees",
        fee_budget_lamports_per_operation=3000000,
        reserves=(
            TokenAmount(asset=SOL, raw=1_000_000_000),
            TokenAmount(asset=ASSETS["USDC"], raw=1_000_000),
        ),
        spending_limits=(
            TokenAmount(asset=ASSETS["JTO"], raw=420 * 10**9),
            TokenAmount(asset=ASSETS["JitoSOL"], raw=850_000_000),
        ),
    )
    with make_client() as client:
        api = Providers(client, get_settings())
        x = capture(
            api,
            sources=(ASSETS["JTO"], ASSETS["JitoSOL"]),
            policy=policy,
            quote_valuation=True,
            direct_sources=frozenset({ASSETS["JitoSOL"]}),
            quote_cushion_raw=2_000_000,
        )
        o = x.inputs.obligations[0]
        second = load_cases()["jip5-bug-bounty-2024"].inputs.obligations[0].payee.address
        bills = (
            o.model_copy(
                update={
                    "id": "hypothetical-A",
                    "amount": Decimal(60),
                    "title": "Hypothetical payment A",
                }
            ),
            o.model_copy(
                update={
                    "id": "hypothetical-B",
                    "amount": Decimal(40),
                    "title": "Hypothetical payment B",
                    "payee": Payee(label="Hypothetical recipient B", address=second),
                }
            ),
        )
        refs = tuple(
            Evidence(
                id="objective." + bill.id.lower(),
                source_type=SourceType.DERIVED,
                description=f"Hypothetical objective: pay {bill.amount} {bill.settlement_asset.symbol} to {bill.payee.address}",
                derived_from=o.evidence_ids,
                observed_at=x.inputs.as_of,
                retrieved_at=x.inputs.as_of,
            )
            for bill in bills
        )
        bills = tuple(
            bill.model_copy(update={"evidence_ids": (ref.id,)})
            for bill, ref in zip(bills, refs, strict=True)
        )
        x = x.model_copy(
            update={
                "inputs": x.inputs.model_copy(
                    update={"obligations": bills, "evidence": (*x.inputs.evidence, *refs)}
                )
            }
        )
        p = evaluate(x.inputs, CaseMode.LIVE, policy, markets=x.markets, quotes=x.quotes)
        print(
            p.readiness,
            [(v.source.asset.symbol, v.source.raw) for v in p.legs],
            [f.detail for f in p.findings if not f.passed][:6],
            flush=True,
        )
        if (
            p.readiness.value != "ready_with_swap"
            or sum(leg.action == LegAction.SWAP for leg in p.legs) != 2
        ):
            raise ValueError(
                "Current evidence did not support the two-source funding demonstration"
            )
        prepared = prepare(api, x, p)
        report = simulate(api, x, prepared)
        verify_scenario(x, Scenario(prepared=prepared, result=report))
        dest.parent.mkdir(exist_ok=True, parents=True)
        if not report.verified:
            dest = dest.with_name("multiswap-runtime-blocked.json")
        with dest.open("x", encoding="utf8") as output:
            json.dump(
                dict(
                    hypothetical=True,
                    funding=x.model_dump(mode="json"),
                    prepared=prepared.model_dump(mode="json"),
                    simulation=report.model_dump(mode="json"),
                ),
                output,
                indent=1,
            )
            output.write("\n")
        print(report.verified, report.checks[-1].effects, report.checks[-1].blocked_reason)
        if not report.verified:
            raise RuntimeError(report.checks[-1].blocked_reason)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--output", type=Path, help="New file only. Defaults to .payday/captures/")
    args = parser.parse_args()
    if args.capture:
        dest = args.output or capture_directory() / "multiswap.json"
        if dest.exists():
            parser.error("Output already exists, refusing to replace it")
        capture_portfolio(dest)
    else:
        for path in sorted((REPO_ROOT / "data/hardening").glob("multiswap*.json")):
            record = json.loads(path.read_bytes())
            if "simulation" not in record:
                continue
            x = FundingInputs.model_validate(record["funding"])
            scenario = Scenario(prepared=record["prepared"], result=record["simulation"])
            verify_scenario(x, scenario)
            check = scenario.result.checks[-1]
            print(path.name, check.simulation.slot, check.effects or check.blocked_reason)

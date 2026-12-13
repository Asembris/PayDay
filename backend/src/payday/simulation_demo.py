"""Record the mainnet funding demonstration or verify the saved financial evidence offline."""

import argparse
import json

from payday.captures import capture_directory
from payday.config import REPO_ROOT, get_settings
from payday.contracts import CaseMode, DraftPurpose, TreasuryPolicy
from payday.contracts.common import Frozen
from payday.funding import evaluate
from payday.funding_demo import capture
from payday.funding_market import FundingInputs
from payday.integrations.assets import ASSETS
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.simulation import SimulationReport, reconcile, simulate
from payday.transaction_tools import (
    PreparationError,
    Prepared,
    build_drafts,
    canonical,
    prepare,
    validate_plan,
)

RECORD = REPO_ROOT / "data" / "simulation" / "hypothetical-usdc.json"


class Scenario(Frozen):
    prepared: Prepared
    result: SimulationReport


class Demonstration(Frozen):
    funding: FundingInputs
    funded: Scenario
    fee_limited: Scenario


def run(api: Providers) -> Demonstration:
    policy = TreasuryPolicy(id="m4-hypothetical-usdc", fee_budget_lamports_per_operation=3_000_000)
    x = capture(
        api,
        sources=(ASSETS["JitoSOL"],),
        policy=policy,
        quote_cushion_raw=2_000_000,
        quote_valuation=True,
    )

    def scenario(example: FundingInputs) -> Scenario:
        plan = evaluate(
            example.inputs,
            CaseMode.LIVE,
            example.policy,
            markets=example.markets,
            quotes=example.quotes,
        )
        prepared = prepare(api, example, plan)
        return Scenario(prepared=prepared, result=simulate(api, example, prepared))

    funded = scenario(x)
    limited = x.model_copy(
        update={
            "policy": policy.model_copy(
                update={
                    "id": "hypothetical-low-fee-cap",
                    "fee_budget_lamports_per_operation": 100_000,
                }
            )
        }
    )
    return Demonstration(funding=x, funded=funded, fee_limited=scenario(limited))


def verify_record(demo: Demonstration) -> None:
    if demo.funded.prepared.plan.policy != demo.funding.policy:
        raise ValueError("Recorded funded plan substituted its policy")
    for scenario in (demo.funded, demo.fee_limited):
        verify_scenario(
            demo.funding.model_copy(update={"policy": scenario.prepared.plan.policy}), scenario
        )


def verify_scenario(x: FundingInputs, scenario: Scenario) -> None:
    if any(check.blocked_code for check in scenario.result.checks[:-1]):
        raise ValueError("Simulation continued after a blocked prerequisite")
    p = scenario.prepared
    if x.policy != p.plan.policy:
        raise ValueError("Scenario policy does not match its funding inputs")
    read = validate_plan(x, p.plan, p.block.observed_at)
    if (
        build_drafts(x, p.plan, read, p.builder, p.tables, p.block, p.additional_builders)
        != p.drafts
    ):
        raise ValueError("Recorded draft differs from instruction evidence")
    if len(scenario.result.checks) > len(p.drafts):
        raise ValueError("Unexpected simulation")
    independent = all(d.purpose == DraftPurpose.FUNDING_SWAP for d in p.drafts)
    if independent != (scenario.result.evidence_scope == "independent_swap_diagnostics"):
        raise ValueError("Simulation scope differs from the prepared messages")
    previous_slot = json.loads(p.block.response_json)["context"]["slot"]
    for draft, check in zip(p.drafts, scenario.result.checks, strict=False):
        raw = json.loads(check.rpc.response_json)
        if raw["context"]["slot"] < previous_slot:
            raise ValueError("Simulation bank precedes the prepared block or prior read")
        previous_slot = raw["context"]["slot"]
        value = raw["value"]
        error = canonical(value["err"]) if value["err"] is not None else None
        if (
            check.simulation.slot,
            check.simulation.error,
            check.simulation.units_consumed,
            check.simulation.logs,
            check.simulation.simulated_at,
        ) != (
            raw["context"]["slot"],
            error,
            value.get("unitsConsumed"),
            tuple(value.get("logs") or ()),
            check.rpc.observed_at,
        ):
            raise ValueError("Reported simulation status differs from RPC evidence")
        validate_plan(x, p.plan, check.rpc.observed_at)
        if check.draft_id != draft.id:
            raise ValueError("Simulation is bound to a different draft")
        try:
            effects = reconcile(
                x, p.plan, draft, read, check.rpc, check.account_read, check.rent_read
            )
        except PreparationError as exc:
            if check.effects is not None or (exc.code, str(exc)) != (
                check.blocked_code,
                check.blocked_reason,
            ):
                raise ValueError("Recorded rejection differs from evidence") from exc
        else:
            if effects != check.effects or check.blocked_code:
                raise ValueError("Recorded financial effects differ from evidence")
    if scenario.result.checks[-1].blocked_code is None and len(scenario.result.checks) != len(
        p.drafts
    ):
        raise ValueError("Missing atomic payment simulation")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    if args.capture:
        with make_client() as client:
            demo = run(Providers(client, get_settings()))
        verify_record(demo)
        if (
            not demo.funded.result.verified
            or demo.fee_limited.result.checks[-1].blocked_code != "fee_budget"
        ):
            raise ValueError(
                str(
                    [
                        (check.blocked_code, check.blocked_reason)
                        for s in (demo.funded, demo.fee_limited)
                        for check in s.result.checks
                    ]
                )
            )
        (capture_directory() / "simulation.json").write_text(
            demo.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
    else:
        demo = Demonstration.model_validate_json(RECORD.read_bytes())
        verify_record(demo)
    for scenario in (demo.funded, demo.fee_limited):
        for check in scenario.result.checks:
            print(
                scenario.prepared.plan.policy.id,
                check.simulation.slot,
                check.simulation.units_consumed,
                check.effects.model_dump_json() if check.effects else check.blocked_reason,
            )


if __name__ == "__main__":
    main()

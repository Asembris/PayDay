"""Paid M6 acceptance checks. The service never accepts an evaluation mutation."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

import httpx

from payday.agent import investigation
from payday.agent.contracts import (
    Investigation,
    InvestigationReport,
    InvestigationResult,
    PaymentObjective,
)
from payday.agent.planner import Planner
from payday.agent.reporting import material
from payday.agent.runtime import development_ledger, run_events
from payday.agent.tools import Toolkit
from payday.agent.verification import verify
from payday.config import REPO_ROOT, get_settings
from payday.contracts import TreasuryPolicy
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.integrations.tiprouter import TREASURY

OUT = REPO_ROOT / ".payday" / "verification"
CASES = {
    "jip5": "jip5-bug-bounty-2024",
    "jip8": "jip8-tiprouter-rent-2024",
    "jip20": "jip20-tiprouter-reimbursement-2025",
    "jip41": "jip41-subdao-strategy-2027",
}
SAMPLE = REPO_ROOT / "data/investigations/payment-5064ace610e44829a9bfdb83bfb3839b.json"


def save(name, result):
    path = OUT / f"{name}-{result.run_id}.json"
    path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf8")
    print(
        name,
        result.status,
        result.verification_status,
        len(result.reviews),
        result.openai_cost_usd
        if result.provider == "openai"
        else f"{result.nvidia_requests} NVIDIA requests",
        result.blockers,
        flush=True,
    )


def change(draft: InvestigationReport, key: str, text=None, refs=None):
    return draft.model_copy(
        update={
            "claims": tuple(
                c.model_copy(
                    update={
                        **({"text": text} if text is not None else {}),
                        **({"evidence_ids": refs} if refs is not None else {}),
                    }
                )
                if c.id == key
                else c
                for c in draft.claims
            )
        }
    )


def run_target(target):
    req = (
        Investigation(case_id=CASES[target])
        if target in CASES
        else Investigation(
            payment=PaymentObjective(
                treasury=TREASURY,
                payee="BuxGAw2bxBAWUynBQvjvSetB98nJtaY4yTDs3BSMXGGg",
                symbol="USDC",
                amount=Decimal("1.75" if target == "direct" else "37.25"),
                deadline=datetime.now(UTC) + timedelta(hours=1),
            ),
            policy=TreasuryPolicy(
                id="hypothetical-direct-usdc" if target == "direct" else "hypothetical-37-25-usdc",
                fee_budget_lamports_per_operation=3000000,
            ),
        )
    )
    for item in run_events(req):
        if isinstance(item, InvestigationResult):
            save(target, item)


def mutation_round():
    # Inject a false report claim only. The underlying replay, planner and verifier remain real.
    req = Investigation(case_id=CASES["jip20"])

    def first_draft(t, *, audit, stopped):
        draft, exhibits = material(t, audit=audit, stopped=stopped)
        return (
            draft
            if audit
            else change(
                draft,
                "required",
                text="The recipient already received 2827.801435757 JitoSOL on chain.",
            )
        ), exhibits

    ledger = development_ledger()
    with make_client() as client, patch.object(investigation, "material", first_draft):
        model = Planner(client, get_settings(), ledger)
        t = Toolkit(req, Providers(client, get_settings()))
        result = investigation.investigate(
            req, t, model, ledger, uuid4().hex, lambda e: None, monotonic(), reviewer=model
        )
        save("intentionally-mutated-revision", result)


def adversarial():
    r = InvestigationResult.model_validate_json(SAMPLE.read_bytes())

    # All evidence is frozen at the historical measurement; only the verifier is online.
    def offline(request):
        raise RuntimeError("Archived evaluation attempted a live provider read")

    with (
        httpx.Client(transport=httpx.MockTransport(offline)) as offline_client,
        make_client() as client,
    ):
        t = Toolkit(r.request, Providers(offline_client, get_settings()))
        t.plan, t.inputs, t.prepared, t.sim = r.plan, r.funding_inputs, r.prepared, r.simulation
        draft, _ = material(t, audit=False)
        cases = [
            ("unaltered_control", draft, True),
            (
                "fabricated_amount",
                change(draft, "required", "The resolved requirement is 999 USDC."),
                False,
            ),
            ("irrelevant_citation", change(draft, "receipt", refs=("source.required",)), False),
            ("wrong_asset", change(draft, "required", "The requirement is 100 JitoSOL."), False),
            (
                "stale_quote",
                change(
                    draft,
                    "receipt",
                    "The recorded Jupiter quote remains executable 24 hours after the bank observation.",
                ),
                False,
            ),
            (
                "governance_approval",
                change(draft, "funding", "The DAO approved the hypothetical payment."),
                False,
            ),
            (
                "actual_execution",
                change(
                    draft,
                    "receipt",
                    "The treasury executed the payment and the recipient received 100 USDC on mainnet.",
                ),
                False,
            ),
        ]
        ledger = development_ledger()
        model = Planner(client, get_settings(), ledger)
        batch = uuid4().hex
        rows = []
        for label, candidate, valid in cases:
            run = uuid4().hex
            start = monotonic()
            review, exhibits = verify(t, candidate, model, run, Decimal("0.75"), start + 60, 0)
            rows.append(
                dict(
                    label=label,
                    intentionally_mutated=not valid,
                    expected_accept=valid,
                    run_id=run,
                    draft=candidate.model_dump(mode="json"),
                    review=review.model_dump(mode="json"),
                    latency_ms=int((monotonic() - start) * 1000),
                )
            )
        (OUT / f"adversarial-{batch}.json").write_text(
            json.dumps(
                dict(
                    source=SAMPLE.name,
                    exhibits=[e.model_dump(mode="json") for e in exhibits],
                    trials=rows,
                ),
                indent=2,
            )
            + "\n",
            encoding="utf8",
        )
        print([(row["label"], len(row["review"]["rejected"])) for row in rows], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "target", choices=[*CASES, "unseen", "direct", "adversarial", "revision", "all"]
    )
    target = parser.parse_args().target
    OUT.mkdir(parents=True, exist_ok=True)
    for name in (
        [*CASES, "unseen", "direct", "adversarial", "revision"] if target == "all" else [target]
    ):
        if name == "adversarial":
            adversarial()
        elif name == "revision":
            mutation_round()
        else:
            run_target(name)

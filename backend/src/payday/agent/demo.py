"""Run an explicitly selected paid acceptance investigation and save its public evidence."""

import argparse
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from payday.agent.contracts import Investigation, InvestigationResult, PaymentObjective
from payday.agent.runtime import run_events
from payday.config import REPO_ROOT
from payday.contracts import TreasuryPolicy
from payday.integrations.tiprouter import TREASURY


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=["jip5", "jip8", "jip20", "jip41", "payment", "rent"])
    target = parser.parse_args().target
    if target.startswith("jip"):
        req = Investigation(
            case_id={
                "jip5": "jip5-bug-bounty-2024",
                "jip8": "jip8-tiprouter-rent-2024",
                "jip20": "jip20-tiprouter-reimbursement-2025",
                "jip41": "jip41-subdao-strategy-2027",
            }[target]
        )
    else:
        req = Investigation(
            payment=PaymentObjective(
                treasury=TREASURY,
                payee="BuxGAw2bxBAWUynBQvjvSetB98nJtaY4yTDs3BSMXGGg",
                symbol="USDC",
                amount=Decimal(100),
                deadline=datetime.now(UTC) + timedelta(hours=1),
            ),
            policy=TreasuryPolicy(
                id=f"hypothetical-{target}",
                fee_budget_lamports_per_operation=3000000 if target == "payment" else 100000,
            ),
        )
    for item in run_events(req):
        if isinstance(item, InvestigationResult):
            dest = REPO_ROOT / ".payday" / "investigations"
            dest.mkdir(parents=True, exist_ok=True)
            (dest / f"{target}-{item.run_id}.json").write_text(
                item.model_dump_json(indent=2) + "\n", encoding="utf8"
            )
            print(
                item.status,
                item.blockers,
                f"NVIDIA requests {item.nvidia_requests}, USD cost unknown"
                if item.provider == "nvidia"
                else f"OpenAI USD {item.openai_cost_usd}, pending {item.outstanding_reservation_usd}",
                flush=True,
            )
        else:
            print(item.seq, item.phase, item.action, item.detail, flush=True)


if __name__ == "__main__":
    main()

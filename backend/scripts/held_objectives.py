"""Capture the preselected held-out objectives once before scoring the verifier."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from payday.agent.contracts import Investigation, InvestigationResult, PaymentObjective
from payday.agent.runtime import run_events
from payday.config import REPO_ROOT
from payday.contracts import TreasuryPolicy
from payday.integrations.tiprouter import TREASURY


def main():
    for name, symbol, amount in (
        ("small-sol", "SOL", "0.000731"),
        ("one-usdc", "USDC", "1.23"),
        ("inventory", None, None),
    ):
        path = REPO_ROOT / f"data/hardening/held-{name}.json"
        if path.exists():
            continue
        request = (
            Investigation(treasury=TREASURY)
            if symbol is None
            else Investigation(
                payment=PaymentObjective(
                    treasury=TREASURY,
                    payee="BuxGAw2bxBAWUynBQvjvSetB98nJtaY4yTDs3BSMXGGg",
                    symbol=symbol,
                    amount=Decimal(amount),
                    deadline=datetime.now(UTC) + timedelta(hours=1),
                ),
                policy=TreasuryPolicy(
                    id="held-out-" + name, fee_budget_lamports_per_operation=3000000
                ),
            )
        )
        for item in run_events(request):
            if isinstance(item, InvestigationResult):
                path.write_text(item.model_dump_json(indent=1) + "\n", encoding="utf8")
                print(name, item.status, item.verification_status, item.openai_cost_usd, flush=True)


if __name__ == "__main__":
    main()

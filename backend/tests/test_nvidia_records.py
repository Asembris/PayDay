import httpx
import pytest

from payday.agent.contracts import NVIDIA_PLANNER, NVIDIA_VERIFIER, InvestigationResult
from payday.agent.reporting import receipt_effects
from payday.agent.tools import Toolkit
from payday.config import REPO_ROOT, Settings
from payday.integrations.provider import Providers


@pytest.mark.parametrize("name", ["payment", "rent", "payment-repeat", "rent-repeat"])
def test_nvidia_simulation_rebuilds_offline(name):
    record = InvestigationResult.model_validate_json(
        (REPO_ROOT / "data/nvidia" / f"{name}.json").read_bytes()
    )
    assert record.provider == "nvidia" and record.verification_status == "verified"
    assert record.reviews[-1].call.model == NVIDIA_VERIFIER
    assert all(e.call.model == NVIDIA_PLANNER for e in record.trace if e.phase == "selected")
    assert record.nvidia_requests >= sum(e.call is not None for e in record.trace)
    assert record.openai_cost_usd == 0 and record.request.payment.hypothetical
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("network"))) as client:
        tools = Toolkit(record.request, Providers(client, Settings(_env_file=None)))
        tools.inputs, tools.plan, tools.prepared, tools.sim = (
            record.funding_inputs,
            record.plan,
            record.prepared,
            record.simulation,
        )
        effects, reason = receipt_effects(tools)
    if name.startswith("payment"):
        assert effects.payment_raw == 100000000 and record.simulation.verified
        assert len(effects.swaps) == 2 and effects.swap_output_raw >= effects.minimum_output_raw
        assert any(e.action == "diagnose" for e in record.trace)
    else:
        assert effects is None and reason and record.status == "blocked"
        assert record.simulation.checks[-1].blocked_code == "fee_budget"

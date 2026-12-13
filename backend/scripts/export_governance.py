"""Read the authority accounts and export an already simulated hypothetical payment."""

import json

from payday.agent.contracts import InvestigationResult
from payday.captures import capture_directory
from payday.config import REPO_ROOT, get_settings
from payday.governance_export import authority_read, check_candidate, export_instructions
from payday.integrations.http import make_client
from payday.integrations.provider import Providers


def main():
    folder = REPO_ROOT / "data/hardening"
    result = InvestigationResult.model_validate_json((folder / "held-one-usdc.json").read_bytes())
    with make_client() as c:
        packet = export_instructions(
            result.funding_inputs,
            result.prepared,
            result.simulation,
            authority_read(Providers(c, get_settings())),
        )
        historical = json.loads(
            (
                REPO_ROOT / "data/investigation_sources/jip20-tiprouter-reimbursement-2025.json"
            ).read_bytes()
        )["payload"]
        checked = check_candidate(
            Providers(c, get_settings()),
            packet,
            historical["proposal"],
            historical["option"],
            historical["index"],
        )
    out = capture_directory()
    (out / "governance-preflight.json").write_text(
        checked.model_dump_json(indent=2) + "\n", encoding="utf8"
    )
    (out / "governance-export.json").write_text(
        packet.model_dump_json(indent=2) + "\n", encoding="utf8"
    )
    print(packet.finalized_slot, len(packet.instructions), packet.compatibility, packet.approval)


if __name__ == "__main__":
    main()

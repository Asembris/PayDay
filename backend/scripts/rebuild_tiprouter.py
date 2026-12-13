"""Verify the committed JIP-8 case against mainnet, ignoring only retrieval times."""

from __future__ import annotations

import argparse
import json
from typing import Any

from payday.captures import capture_directory
from payday.config import REPO_ROOT, get_settings
from payday.contracts import CaseMode, DemoCase
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.integrations.tiprouter import CASE_ID, replay_inputs, replay_outcome

PATH = REPO_ROOT / "data/demo_cases/jip8_tiprouter_rent_2024.json"


def facts(case: DemoCase) -> dict[str, Any]:
    data = case.model_dump(mode="json")
    for section in ("inputs", "ground_truth"):
        for ref in data[section]["evidence"]:
            ref.pop("retrieved_at")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="save a separate local capture before comparison"
    )
    args = parser.parse_args()
    with make_client() as client:
        api = Providers(client, get_settings())
        inputs = replay_inputs(api)
        truth = replay_outcome(api)
    case = DemoCase(
        id=CASE_ID,
        title="JIP-8: Funding TipRouter rent from staked treasury assets",
        summary="Historical review of the published keeper funding request at the December 1 treasury cutoff.",
        mode=CaseMode.REPLAY,
        inputs=inputs,
        ground_truth=truth,
    )
    if args.write:
        (capture_directory() / PATH.name).write_text(
            json.dumps(case.model_dump(mode="json", exclude_none=True), indent=2) + "\n",
            encoding="utf-8",
        )
    if facts(case) != facts(DemoCase.model_validate_json(PATH.read_bytes())):
        raise SystemExit("Replay differs from committed evidence")
    print(
        f"Verified {case.id} at slot {inputs.treasury.slot}: {len(inputs.evidence)} input references and {len(truth.evidence)} held-out reference"
    )


if __name__ == "__main__":
    main()

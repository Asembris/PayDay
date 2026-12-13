"""Snapshot every Jito DAO on-chain proposal (read-only) under .payday/captures/."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from typing import Any

from payday.captures import capture_directory
from payday.config import get_settings
from payday.integrations.http import make_client
from payday.integrations.spl_governance import JITO_GOVERNANCE_PROGRAM, decode_proposal


def main() -> None:
    s = get_settings()
    with make_client(timeout=90) as client:

        def rpc(method: str, params: list[Any]) -> Any:
            r = client.post(
                s.helius_rpc_url(),
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )
            r.raise_for_status()
            return r.json()["result"]

        slot = rpc("getSlot", [])
        accounts = rpc(
            "getProgramAccounts",
            [
                JITO_GOVERNANCE_PROGRAM,
                {"encoding": "base64", "filters": [{"memcmp": {"offset": 0, "bytes": "F"}}]},
            ],
        )
    rows = []
    for a in accounts:
        p = decode_proposal(base64.b64decode(a["account"]["data"][0]))
        rows.append(
            {
                "proposal": a["pubkey"],
                "name": p.name,
                "state": p.state.value,
                "option_weights_jto": {o.label: o.vote_weight // 10**9 for o in p.options},
                "deny_weight_jto": (p.deny_vote_weight or 0) // 10**9,
                "transactions": [
                    [o.transactions_executed, o.transactions_count] for o in p.options
                ],
                "voting_at": p.voting_at and p.voting_at.isoformat(),
                "voting_completed_at": p.voting_completed_at and p.voting_completed_at.isoformat(),
                "executing_at": p.executing_at and p.executing_at.isoformat(),
                "draft_at": p.draft_at.isoformat(),
            }
        )
    rows.sort(key=lambda r: r["draft_at"])
    out = capture_directory() / "jito-onchain-proposals.json"
    out.write_text(
        json.dumps(
            {
                "program": JITO_GOVERNANCE_PROGRAM,
                "slot": slot,
                "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "proposal_count": len(rows),
                "proposals": rows,
            },
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    jips = [r for r in rows if r["name"].upper().startswith("JIP")]
    print(f"slot {slot}: {len(rows)} proposals decoded, {len(jips)} JIPs")
    for r in rows:
        if any(t in r["name"] for t in ("JIP-5:", "JIP 20", "JIP-4")):
            print(" ", r["state"], r["name"][:60], r["transactions"])


if __name__ == "__main__":
    main()

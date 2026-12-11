"""Read the current Jito proposal census and inspect outstanding approved payloads."""

import base64
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime

from payday.config import REPO_ROOT, get_settings
from payday.integrations.governance import current_proposal
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.integrations.spl_governance import JITO_GOVERNANCE_PROGRAM, decode_proposal


def main():
    with make_client(timeout=45) as client:
        api = Providers(client, get_settings())
        r = api.rpc(
            "getProgramAccounts",
            [
                JITO_GOVERNANCE_PROGRAM,
                {
                    "encoding": "base64",
                    "withContext": True,
                    "commitment": "finalized",
                    "filters": [{"memcmp": {"offset": 0, "bytes": "F"}}],
                },
            ],
        )
        rows = []
        for row in r["value"]:
            data = base64.b64decode(row["account"]["data"][0], validate=True)
            p = decode_proposal(data)
            rows.append(
                dict(
                    address=row["pubkey"],
                    governance=p.governance,
                    name=p.name,
                    state=p.state.value,
                    draft_at=p.draft_at.isoformat(),
                    counts=[[o.transactions_executed, o.transactions_count] for o in p.options],
                    sha256=hashlib.sha256(data).hexdigest(),
                )
            )
        candidates = [
            row
            for row in rows
            if row["state"] in ("Succeeded", "Executing", "ExecutingWithErrors")
            and any(a < b for a, b in row["counts"])
        ]
        payloads = {
            row["address"]: current_proposal(api, row["address"]).model_dump(mode="json")
            for row in candidates
        }
        report = dict(
            captured_at=datetime.now(UTC).isoformat(),
            slot=r["context"]["slot"],
            program=JITO_GOVERNANCE_PROGRAM,
            states=dict(Counter(row["state"] for row in rows)),
            proposals=sorted(rows, key=lambda row: row["draft_at"]),
            outstanding=payloads,
        )
        dest = REPO_ROOT / "data/hardening"
        dest.mkdir(exist_ok=True)
        (dest / "proposal-census.json").write_text(
            json.dumps(report, indent=1) + "\n", encoding="utf8"
        )
        print(report["slot"], report["states"], [(r["address"], r["name"]) for r in candidates])


if __name__ == "__main__":
    main()

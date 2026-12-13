"""Capture read-only evidence for the Pyth reserve mandate; PYTH trading is outside Payday scope."""

import base64
import json
from datetime import UTC, datetime

from payday.agent.contracts import Investigation, InvestigationResult
from payday.agent.runtime import run_events
from payday.captures import capture_directory
from payday.config import get_settings
from payday.integrations.assets import SPL
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.integrations.spl_governance import decode_proposal

OPS = "GAdn7TZhszf5KTfwNRx3A2nP6KCRFEWucZubgdEqbJA2"
DAO = "Gx4MBPb1vqZLJajZmsKLg8fGw9ErhoKsR8LeKcCKFyak"
PROPOSALS = [
    "2qkHmHEi7r5Cz5tG2u2VNtTbD5XFmZGfdQicDhXFqAKo",
    "BnfQZXqAs6c6uibxkyLRBMYQChfpCauXAt3bNmAtNKq9",
]
INBOUND = "3ku5oi9XG6Wxm81TKomFidHCnzT7wXVx7djJzJGSG3XUmQzw45CmkCLjYHMCWhrWEfk19Taz7pqdXDUZWsDup5LP"
PREVIOUS = "Wzyd58ZfK8gedrSLLqaLjVTX5jhYaB7r5MZWQoZxWQumxhsHw9AzghD1UdXD9m899UWVdDubackaTARNuLxDm6A"


def main():
    out = capture_directory()
    with make_client() as client:
        api = Providers(client, get_settings())
        states = []
        for address in PROPOSALS:
            r = api.rpc(
                "getAccountInfo", [address, {"encoding": "base64", "commitment": "finalized"}]
            )
            p = decode_proposal(base64.b64decode(r["value"]["data"][0]))
            states.append(
                dict(
                    address=address,
                    raw=r,
                    name=p.name,
                    state=p.state.value,
                    governance=p.governance,
                )
            )
        transactions = {}
        for sig in [INBOUND, PREVIOUS]:
            raw = api.rpc(
                "getTransaction",
                [
                    sig,
                    {
                        "encoding": "jsonParsed",
                        "commitment": "finalized",
                        "maxSupportedTransactionVersion": 0,
                    },
                ],
            )
            assert sig == raw["transaction"]["signatures"][0] and raw["meta"]["err"] is None
            transactions[sig] = dict(
                slot=raw["slot"],
                block_time=raw["blockTime"],
                pre=raw["meta"]["preTokenBalances"],
                post=raw["meta"]["postTokenBalances"],
            )
        tokens = api.rpc(
            "getTokenAccountsByOwner",
            [OPS, {"programId": SPL}, {"encoding": "jsonParsed", "commitment": "finalized"}],
        )
        report = dict(
            captured_at=datetime.now(UTC).isoformat(),
            dao=DAO,
            ops=OPS,
            proposals=states,
            transactions=transactions,
            ops_tokens=tokens,
        )
        (out / "pyth-mandate.json").write_text(
            json.dumps(report, indent=2, default=str) + "\n", encoding="utf8"
        )
        print([(r["name"], r["state"]) for r in states])
        print(
            [
                (
                    a["account"]["data"]["parsed"]["info"]["mint"],
                    a["account"]["data"]["parsed"]["info"]["tokenAmount"]["uiAmountString"],
                )
                for a in tokens["value"]
            ]
        )
    for item in run_events(Investigation(proposal=PROPOSALS[0], max_steps=5, max_cost_usd="0.2")):
        if isinstance(item, InvestigationResult):
            (out / "pyth-investigation.json").write_text(
                item.model_dump_json(indent=2) + "\n", encoding="utf8"
            )
            print(item.status, item.blockers)


if __name__ == "__main__":
    main()

"""Inspect the bounded finalized PYTH movements between the last delivery and census slot."""

import json

from payday.captures import capture_directory
from payday.config import REPO_ROOT, get_settings
from payday.integrations.http import make_client
from payday.integrations.provider import Providers

PYTH = "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3"


def main():
    folder = REPO_ROOT / "data/hardening"
    pinned = json.loads((folder / "pyth-mandate.json").read_bytes())
    account = next(
        a["pubkey"]
        for a in pinned["ops_tokens"]["value"]
        if a["account"]["data"]["parsed"]["info"]["mint"] == PYTH
    )
    previous = min(tx["slot"] for tx in pinned["transactions"].values())
    end = pinned["ops_tokens"]["context"]["slot"]
    opts = {
        "sortOrder": "asc",
        "limit": 100,
        "transactionDetails": "full",
        "encoding": "jsonParsed",
        "commitment": "finalized",
        "maxSupportedTransactionVersion": 0,
        "filters": {"slot": {"gte": previous + 1, "lte": end}, "status": "succeeded"},
    }
    transactions = []
    cursor = None
    with make_client(timeout=45) as c:
        provider = Providers(c, get_settings())
        for _ in range(8):
            query = dict(opts, **({"paginationToken": cursor} if cursor else {}))
            response = provider.rpc("getTransactionsForAddress", [account, query])
            transactions.extend(response["data"])
            cursor = response.get("paginationToken")
            if not cursor or not response["data"]:
                break
    rows = []
    for tx in transactions:
        keys = [k["pubkey"] for k in tx["transaction"]["message"]["accountKeys"]]
        index = keys.index(account)
        meta = tx["meta"]

        def tokens(side, meta=meta, index=index):
            return next(
                int(r["uiTokenAmount"]["amount"])
                for r in meta[side]
                if r["accountIndex"] == index and r["mint"] == PYTH and r["owner"] == pinned["ops"]
            )

        rows.append(
            dict(
                signature=tx["transaction"]["signatures"][0],
                slot=tx["slot"],
                time=tx["blockTime"],
                pre=tokens("preTokenBalances"),
                post=tokens("postTokenBalances"),
                programs=[i["programId"] for i in tx["transaction"]["message"]["instructions"]],
            )
        )
    output = dict(account=account, request=opts, pagination_token=cursor, rows=rows)
    (capture_directory() / "pyth-council-flows.json").write_text(
        json.dumps(output, indent=1, default=str) + "\n", encoding="utf8"
    )
    print("Transactions", len(rows), "from", previous, "through", end)
    print(
        "Opening and closing raw PYTH:",
        rows[0]["pre"],
        rows[-1]["post"],
        "credits",
        sum(r["post"] > r["pre"] for r in rows),
        "debits",
        sum(r["post"] < r["pre"] for r in rows),
        "more pages",
        bool(cursor),
    )


if __name__ == "__main__":
    main()

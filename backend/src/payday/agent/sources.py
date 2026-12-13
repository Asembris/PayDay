"""Capture neutral source extracts for offline, cutoff-bounded governance investigations."""

import hashlib
import re
from datetime import datetime
from decimal import Decimal

from payday.captures import capture_directory
from payday.cases import load_cases
from payday.config import REPO_ROOT, get_settings
from payday.contracts import Evidence, TokenAmount
from payday.contracts.common import Frozen, UtcDatetime
from payday.integrations.assets import ASSETS
from payday.integrations.governance import Payload, forum_terms, inserted_payload
from payday.integrations.http import make_client
from payday.integrations.provider import Providers
from payday.integrations.treasury import historical_inventory

ROOT = REPO_ROOT / "data" / "investigation_sources"
# Source locators only. Financial observations are read from the historical providers.
LOCATORS = {
    "jip20-tiprouter-reimbursement-2025": (1527, 2),
    "jip41-subdao-strategy-2027": (2060, 2),
}


class Mention(Frozen):
    excerpt: str
    asset: str
    amount: Decimal | None
    offset: int


class SourcePacket(Frozen):
    cutoff: UtcDatetime
    forum: Evidence
    text_sha256: str
    pricing_excerpts: tuple[str, ...]
    mentions: tuple[Mention, ...]
    payload: Payload | None = None
    vault_balance: TokenAmount | None = None
    vault_account: str | None = None
    vault_evidence: tuple[Evidence, ...] = ()


def mentions(text: str) -> tuple[Mention, ...]:
    tokens = "|".join(map(re.escape, sorted(ASSETS, key=len, reverse=True)))
    pattern = rf"(?<![\w.])(?:(\d[\d,]*(?:\.\d+)?)\s*(k|m|million|thousand)?\s+)?({tokens})\b"
    result = []
    for m in re.finditer(pattern, text, re.I):
        symbol = next(s for s in ASSETS if s.lower() == m[3].lower())
        scale = {"k": 1000, "thousand": 1000, "m": 1000000, "million": 1000000}.get(
            (m[2] or "").lower(), 1
        )
        number = Decimal(m[1].replace(",", "")) * scale if m[1] else None
        result.append(
            Mention(
                asset=symbol,
                amount=number,
                excerpt=text[max(0, m.start() - 63) : m.end() + 53],
                offset=m.start(),
            )
        )
    return tuple(result)


def capture_sources(api: Providers, case_id: str) -> SourcePacket:
    case = load_cases()[case_id].inputs
    post, rev = LOCATORS[case_id]
    forum = forum_terms(api, post, rev, case.as_of)
    packet = SourcePacket(
        cutoff=case.as_of,
        forum=forum.evidence,
        text_sha256=hashlib.sha256(forum.text.encode()).hexdigest(),
        pricing_excerpts=tuple(
            forum.text[max(0, m.start() - 45) : m.end() + 65]
            for m in re.finditer(
                r"\b(?:twap|vwap|oracle|fixing|conversion rate|exchange rate|price at settlement|spot price)\b",
                forum.text,
                re.I,
            )
        ),
        mentions=mentions(forum.text),
    )
    if post == 1527:
        packet = packet.model_copy(
            update={
                "payload": inserted_payload(
                    api,
                    "9jxZW8LxApcqxkFvd8bGUbPyCD8faUptCc3oFqWrFtrh",
                    "ERh8VtugtQcZh8HhqMJe1WabAV9o7tmQw7GAX1VRUhUG",
                    359739383,
                )
            }
        )
    else:
        slot = 480199510
        address = "9FhhAP1G6RZJ1cgfUC4D7883929ns68PmFkzh7nj16SU"
        cfg = {
            "sortOrder": "desc",
            "limit": 1,
            "transactionDetails": "full",
            "encoding": "jsonParsed",
            "commitment": "finalized",
            "maxSupportedTransactionVersion": 0,
            "filters": {"slot": {"lte": slot}},
        }
        tx = api.rpc("getTransactionsForAddress", [address, cfg])["data"][0]
        keys = [k["pubkey"] for k in tx["transaction"]["message"]["accountKeys"]]
        owner = next(
            b["owner"]
            for b in tx["meta"]["postTokenBalances"]
            if b["accountIndex"] == keys.index(address)
        )
        inv = historical_inventory(api, owner, slot, (address,), native=False)
        packet = packet.model_copy(
            update={
                "vault_balance": inv.snapshot.holdings[0].amount,
                "vault_account": address,
                "vault_evidence": inv.evidence,
            }
        )
    return packet


def read_sources(case_id: str, cutoff: datetime) -> SourcePacket:
    if case_id not in LOCATORS:
        raise ValueError("No pinned forum revision for this case")
    packet = SourcePacket.model_validate_json((ROOT / f"{case_id}.json").read_bytes())
    refs = [
        packet.forum,
        *packet.vault_evidence,
        *([packet.payload.evidence] if packet.payload else []),
    ]
    if packet.cutoff != cutoff or any(e.observed_at > cutoff or e.use != "archive" for e in refs):
        raise ValueError("Source packet violates case cutoff")
    return packet


if __name__ == "__main__":
    dest = capture_directory()
    with make_client() as client:
        for key in LOCATORS:
            result = capture_sources(Providers(client, get_settings()), key)
            (dest / f"{key}.json").write_text(
                result.model_dump_json(indent=2) + "\n", encoding="utf8"
            )

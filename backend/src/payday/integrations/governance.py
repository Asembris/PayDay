"""Read Jito governance accounts and immutable, slot-bounded governance instructions."""

from __future__ import annotations

import base64
import re
from datetime import UTC, datetime
from decimal import Decimal
from html.parser import HTMLParser
from typing import Any

from payday.contracts import Evidence, SourceType
from payday.contracts.common import Frozen
from payday.integrations.assets import ASSETS, MINTS, SPL, SYSTEM, TOKEN_2022
from payday.integrations.provider import ProviderError, Providers, evidence
from payday.integrations.scope import UnsupportedGovernanceProgramError
from payday.integrations.spl_governance import (
    JITO_GOVERNANCE_PROGRAM,
    PROPOSAL_TRANSACTION_V2,
    BorshReader,
    Proposal,
    b58decode,
    decode_proposal,
)
from payday.money import from_base_units


class Instruction(Frozen):
    program: str
    accounts: tuple[str, ...]
    kind: str
    raw: int | None = None
    source: str | None = None
    destination: str | None = None
    mint: str | None = None


class Payload(Frozen):
    address: str
    proposal: str
    option: int
    index: int
    instructions: tuple[Instruction, ...]
    evidence: Evidence


def read_instructions(r: BorshReader) -> tuple[Instruction, ...]:
    result = []
    for _ in range(r.u32()):
        program = r.pubkey()
        keys = []
        for _ in range(r.u32()):
            keys.append(r.pubkey())
            if r.u8() > 1 or r.u8() > 1:
                raise ProviderError("Invalid instruction account flags")
        data = r.blob()
        kind, start, destination, mint = "unsupported", 0, 0, None
        if program == SYSTEM and data[:4] == bytes([2, 0, 0, 0]) and len(data) == 12:
            kind, start, destination = "native_transfer", 4, 1
        elif program in (SPL, TOKEN_2022):
            if data[:1] == bytes([3]) and len(data) == 9:
                kind, start, destination = "token_transfer", 1, 1
            elif data[:1] == bytes([12]) and len(data) == 10:
                kind, start, destination, mint = "token_transfer_checked", 1, 2, keys[1]
        transfer = kind != "unsupported"
        result.append(
            Instruction(
                program=program,
                accounts=tuple(keys),
                kind=kind,
                raw=int.from_bytes(data[start : start + 8], "little") if transfer else None,
                source=keys[0] if transfer else None,
                destination=keys[destination] if transfer else None,
                mint=mint,
            )
        )
    return tuple(result)


def payload_body(r: BorshReader, address: str, proposal: str, ref: Evidence) -> Payload:
    option, index = r.u8(), r.u16()
    r.u32()  # legacy hold-up time
    return Payload(
        address=address,
        proposal=proposal,
        option=option,
        index=index,
        instructions=read_instructions(r),
        evidence=ref,
    )


class ProposalRead(Frozen):
    address: str
    proposal: Proposal
    payloads: tuple[Payload, ...]
    evidence: Evidence


def require_program(program: str) -> None:
    if program != JITO_GOVERNANCE_PROGRAM:
        raise UnsupportedGovernanceProgramError(program, JITO_GOVERNANCE_PROGRAM)


def current_proposal(
    api: Providers, address: str, *, program: str = JITO_GOVERNANCE_PROGRAM
) -> ProposalRead:
    require_program(program)
    config = {"commitment": "finalized", "encoding": "base64"}
    row = api.rpc("getAccountInfo", [address, config])
    if not row["value"]:
        raise ValueError("Unknown Jito proposal")
    require_program(row["value"]["owner"])
    proposal = decode_proposal(base64.b64decode(row["value"]["data"][0], validate=True))
    ref = evidence(
        SourceType.ONCHAIN_PROPOSAL,
        address,
        "Current finalized ProposalV2",
        datetime.now(UTC),
        row["context"]["slot"],
    )
    payloads = []
    accounts = api.rpc(
        "getProgramAccounts",
        [
            JITO_GOVERNANCE_PROGRAM,
            {
                **config,
                "withContext": True,
                "filters": [
                    {"memcmp": {"offset": 0, "bytes": "E"}},
                    {"memcmp": {"offset": 1, "bytes": address}},
                ],
            },
        ],
    )
    for a in accounts["value"]:
        r = BorshReader(base64.b64decode(a["account"]["data"][0], validate=True))
        if (
            a["account"]["owner"] != JITO_GOVERNANCE_PROGRAM
            or r.u8() != PROPOSAL_TRANSACTION_V2
            or r.pubkey() != address
        ):
            raise ProviderError("Payload does not belong to proposal")
        ev = evidence(
            SourceType.ONCHAIN_PROPOSAL,
            a["pubkey"],
            "Current finalized ProposalTransactionV2",
            datetime.now(UTC),
            accounts["context"]["slot"],
        )
        payloads.append(payload_body(r, a["pubkey"], address, ev))
    return ProposalRead(
        address=address,
        proposal=proposal,
        payloads=tuple(sorted(payloads, key=lambda p: (p.option, p.index))),
        evidence=ref,
    )


def archived_transaction(api: Providers, signature: str, slot: int) -> dict[str, Any]:
    tx = api.rpc(
        "getTransaction",
        [
            signature,
            {
                "encoding": "jsonParsed",
                "commitment": "finalized",
                "maxSupportedTransactionVersion": 0,
            },
        ],
    )
    if (
        not isinstance(tx, dict)
        or tx["slot"] > slot
        or tx["transaction"]["signatures"][0] != signature
        or tx["meta"]["err"] is not None
    ):
        raise ProviderError("No matching successful transaction at cutoff")
    return tx


def inserted_payload(
    api: Providers,
    proposal: str,
    address: str,
    slot: int,
    *,
    program: str = JITO_GOVERNANCE_PROGRAM,
) -> Payload:
    """Return a historical insertion only when it is the last successful touch at cutoff."""
    require_program(program)
    rows = api.rpc(
        "getTransactionsForAddress",
        [
            address,
            {
                "limit": 1,
                "sortOrder": "desc",
                "commitment": "finalized",
                "filters": {"slot": {"lte": slot}, "status": "succeeded"},
            },
        ],
    )["data"]
    if not rows:
        raise ProviderError("No payload history at cutoff")
    sig = rows[0]["signature"]
    tx = archived_transaction(api, sig, slot)
    for ix in tx["transaction"]["message"]["instructions"]:
        if (
            ix["programId"] != JITO_GOVERNANCE_PROGRAM
            or ix.get("accounts", [])[1:2] != [proposal]
            or ix["accounts"][4:5] != [address]
        ):
            continue
        r = BorshReader(b58decode(ix["data"]))
        if r.u8() == 9:  # GovernanceInstruction::InsertTransaction
            ev = evidence(
                SourceType.ONCHAIN_TRANSACTION,
                sig,
                f"InsertTransaction for {address}",
                datetime.fromtimestamp(tx["blockTime"], UTC),
                tx["slot"],
                use="archive",
            )
            return payload_body(r, address, proposal, ev)
    raise ProviderError("Latest payload touch is not a verifiable insertion")


class ProposalIntent(Frozen):
    address: str
    name: str
    description: str
    evidence: Evidence


def proposal_intent(
    api: Providers, address: str, slot: int, *, program: str = JITO_GOVERNANCE_PROGRAM
) -> ProposalIntent:
    require_program(program)
    rows = api.rpc(
        "getTransactionsForAddress",
        [
            address,
            {
                "sortOrder": "asc",
                "limit": 1,
                "commitment": "finalized",
                "filters": {"slot": {"lte": slot}, "status": "succeeded"},
            },
        ],
    )["data"]
    if not rows:
        raise ProviderError("No proposal at cutoff")
    sig = rows[0]["signature"]
    tx = archived_transaction(api, sig, slot)
    for ix in tx["transaction"]["message"]["instructions"]:
        if ix["programId"] == JITO_GOVERNANCE_PROGRAM and ix.get("accounts", [])[1:2] == [address]:
            r = BorshReader(b58decode(ix["data"]))
            if r.u8() == 6:
                ref = evidence(
                    SourceType.ONCHAIN_TRANSACTION,
                    sig,
                    f"CreateProposal for {address}",
                    datetime.fromtimestamp(tx["blockTime"], UTC),
                    tx["slot"],
                    use="archive",
                )
                return ProposalIntent(
                    address=address, name=r.string(), description=r.string(), evidence=ref
                )
    raise ProviderError("Cannot verify proposal creation")


class ExecutionRead(Frozen):
    transfers: tuple[Instruction, ...]
    evidence: Evidence


def executed_transfers(
    api: Providers,
    proposal: str,
    signature: str,
    slot: int,
    *,
    program: str = JITO_GOVERNANCE_PROGRAM,
) -> ExecutionRead:
    require_program(program)
    tx = archived_transaction(api, signature, slot)
    outer = tx["transaction"]["message"]["instructions"]
    transfers = []
    found = False
    for group in tx["meta"]["innerInstructions"]:
        ix = outer[group["index"]]
        if (
            ix["programId"] != JITO_GOVERNANCE_PROGRAM
            or ix.get("accounts", [])[1:2] != [proposal]
            or b58decode(ix["data"]) != bytes([16])
        ):
            continue
        found = True
        for child in group["instructions"]:
            transfer_program = child["programId"]
            parsed = child.get("parsed", {})
            if parsed.get("type") not in (
                "transfer",
                "transferChecked",
            ) or transfer_program not in (
                SYSTEM,
                SPL,
                TOKEN_2022,
            ):
                continue
            info = parsed["info"]
            raw = (
                info["lamports"]
                if transfer_program == SYSTEM
                else (
                    info["amount"]
                    if parsed["type"] == "transfer"
                    else info["tokenAmount"]["amount"]
                )
            )
            transfers.append(
                Instruction(
                    program=transfer_program,
                    accounts=(info["source"], info["destination"]),
                    kind=parsed["type"],
                    source=info["source"],
                    destination=info["destination"],
                    mint=info.get("mint"),
                    raw=int(raw),
                )
            )
    if not found:
        raise ProviderError("No matching governance execution")
    ref = evidence(
        SourceType.ONCHAIN_TRANSACTION,
        signature,
        f"Executed transfers under governance proposal {proposal}",
        datetime.fromtimestamp(tx["blockTime"], UTC),
        tx["slot"],
        use="evaluation",
    )
    return ExecutionRead(transfers=tuple(transfers), evidence=ref)


class _RevisionText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.deleted = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "del":
            self.deleted += 1
        if tag in ("p", "br", "li"):
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "del":
            self.deleted -= 1

    def handle_data(self, data: str) -> None:
        if not self.deleted:
            self.parts.append(data)


class ForumTerms(Frozen):
    text: str
    evidence: Evidence


def forum_terms(api: Providers, post: int, revision: int, as_of: datetime) -> ForumTerms:
    path = f"/posts/{post}/revisions/{revision}.json" if revision > 1 else f"/posts/{post}.json"
    row = api.forum(path)
    if revision == 1:
        if row["id"] != post or row["version"] != 1:
            raise ProviderError("Original forum post has been revised")
        html, stamp = row["cooked"], row["updated_at"]
    else:
        if row["post_id"] != post or row["current_revision"] != revision:
            raise ProviderError("Forum revision identity mismatch")
        html, stamp = row["body_changes"]["inline"], row["created_at"]
    observed = datetime.fromisoformat(stamp)
    if observed > as_of:
        raise ValueError("Forum revision postdates cutoff")
    parser = _RevisionText()
    parser.feed(html)
    ref = evidence(
        SourceType.GOVERNANCE_FORUM,
        "https://forum.jito.network" + path,
        f"Published forum post {post} revision {revision}",
        observed,
        use="archive",
    )
    return ForumTerms(text=" ".join("".join(parser.parts).split()), evidence=ref)


class Reconciliation(Frozen):
    text_assets: tuple[str, ...]
    payload_assets: tuple[str, ...]
    text_amount_mentions: dict[str, tuple[Decimal, ...]]
    payload: Payload
    review_required: bool
    evidence: tuple[Evidence, ...]


def reconcile(
    api: Providers,
    post: int,
    revision: int,
    proposal: str,
    address: str,
    slot: int,
    *,
    program: str = JITO_GOVERNANCE_PROGRAM,
) -> Reconciliation:
    """Screen literal asset mentions for manual review. Unchecked SPL mints stay unresolved."""
    require_program(program)
    cutoff = datetime.fromtimestamp(api.rpc("getBlockTime", [slot]), UTC)
    intent = proposal_intent(api, proposal, slot)
    # Read only stable topic identity from the current post. Its body is never used as historical text.
    metadata = api.forum(f"/posts/{post}.json")
    if metadata["id"] != post or metadata["post_number"] != 1:
        raise ProviderError("Expected the original proposal post")
    slug, topic = re.escape(metadata["topic_slug"]), int(metadata["topic_id"])
    if not re.search(
        rf"https://forum\.jito\.network/t/(?:{slug}(?:/{topic})?|{topic})(?=[/\s.,)]|$)",
        intent.description,
    ):
        raise ProviderError("Proposal does not reference this forum topic")
    terms = forum_terms(api, post, revision, cutoff)
    payload = inserted_payload(api, proposal, address, slot)
    mentioned = tuple(s for s in ASSETS if re.search(rf"\b{re.escape(s)}\b", terms.text, re.I))
    amounts = {
        s: tuple(
            Decimal(n.replace(",", ""))
            for n in re.findall(
                rf"(?<![\d.])([\d,]+(?:\.\d+)?)\s+{re.escape(s)}\b", terms.text, re.I
            )
        )
        for s in mentioned
    }
    assets = set()
    for ix in payload.instructions:
        if ix.kind == "native_transfer":
            assets.add("SOL")
        elif ix.mint in MINTS:
            assets.add(MINTS[str(ix.mint)].symbol)
        else:
            assets.add("unknown")
    return Reconciliation(
        text_assets=mentioned,
        payload_assets=tuple(sorted(assets)),
        text_amount_mentions=amounts,
        payload=payload,
        review_required=not assets
        or assets != set(mentioned)
        or "unknown" in assets
        or len(payload.instructions) != 1
        or not all(
            ix.raw is not None
            and set(amounts.get(s, ())) == {from_base_units(ix.raw, ASSETS[s].decimals)}
            for ix in payload.instructions
            for s in assets
            if s in ASSETS
        ),
        evidence=(intent.evidence, terms.evidence, payload.evidence),
    )

"""Read finalized balances by mint, retaining the account and slot behind each observation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from pydantic import computed_field

from payday.contracts import (
    Asset,
    Evidence,
    HoldingsCompleteness,
    SourceType,
    TokenAmount,
    TreasuryHolding,
    TreasurySnapshot,
)
from payday.contracts.common import Frozen
from payday.integrations.assets import SOL, SPL, TOKEN_2022, verified
from payday.integrations.provider import ProviderError, Providers, evidence


class Exclusion(Frozen):
    account: str
    mint: str | None
    raw: int | None
    reason: str
    evidence_id: str


class Inventory(Frozen):
    snapshot: TreasurySnapshot
    exclusions: tuple[Exclusion, ...]
    evidence: tuple[Evidence, ...]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def totals(self) -> tuple[TokenAmount, ...]:
        amounts: dict[Asset, int] = {}
        for h in self.snapshot.holdings:
            asset = h.amount.asset
            amounts[asset] = amounts.get(asset, 0) + h.amount.raw
        return tuple(
            TokenAmount(asset=a, raw=amounts[a]) for a in sorted(amounts, key=lambda a: a.symbol)
        )


def units(value: object) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, (str, int))
        or not str(value).isascii()
        or not str(value).isdigit()
    ):
        raise ProviderError("Invalid base units")
    amount = int(value)
    if amount >= 2**64:
        raise ProviderError("Base units exceed unsigned 64-bit range")
    return amount


def inventory(api: Providers, owner: str) -> Inventory:
    reads = [("getBalance", [owner, {"commitment": "finalized"}])]
    for program in (SPL, TOKEN_2022):
        reads.append(
            (
                "getTokenAccountsByOwner",
                [
                    owner,
                    {"programId": program},
                    {"encoding": "jsonParsed", "commitment": "finalized"},
                ],
            )
        )
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = [pool.submit(api.rpc, m, p) for m, p in reads]
        results = [f.result() for f in pending]
    now = datetime.now(UTC)
    slots = [units(r["context"]["slot"]) for r in results]
    refs = []
    holdings = []
    excluded = []
    seen = set()
    for idx, (program, result) in enumerate(zip(("native", SPL, TOKEN_2022), results, strict=True)):
        ref = evidence(
            SourceType.ONCHAIN_ACCOUNT,
            owner,
            f"{reads[idx][0]} finalized {program}",
            now,
            slots[idx],
        )
        refs.append(ref)
        if idx == 0:
            holdings.append(
                TreasuryHolding(
                    owner=owner,
                    amount=TokenAmount(asset=SOL, raw=units(result["value"])),
                    evidence_ids=(ref.id,),
                )
            )
            continue
        for row in result["value"]:
            account = row["pubkey"]
            if account in seen:
                raise ProviderError("Duplicate token account in inventory")
            seen.add(account)
            data = row["account"]
            if data["owner"] != program:
                raise ProviderError("Account program mismatch")
            parsed = data["data"]
            info = parsed.get("parsed", {}).get("info") if isinstance(parsed, dict) else None
            if not info:
                excluded.append(
                    Exclusion(
                        account=account,
                        mint=None,
                        raw=None,
                        reason="Unparsed token account",
                        evidence_id=ref.id,
                    )
                )
                continue
            if info["owner"] != owner:
                raise ProviderError("Token authority mismatch")
            token = info["tokenAmount"]
            raw = units(token["amount"])
            mint = info["mint"]
            if any(
                extension.get("extension") == "confidentialTransferAccount"
                for extension in info.get("extensions", [])
            ):
                excluded.append(
                    Exclusion(
                        account=account,
                        mint=mint,
                        raw=None,
                        reason="Confidential component cannot be valued from the public token amount",
                        evidence_id=ref.id,
                    )
                )
            asset = verified(mint, token["decimals"], program)
            if asset is None or info["state"] != "initialized":
                excluded.append(
                    Exclusion(
                        account=account,
                        mint=mint,
                        raw=raw,
                        reason="Unverified mint, program or decimals"
                        if asset is None
                        else f"Account state {info['state']}",
                        evidence_id=ref.id,
                    )
                )
            else:
                holdings.append(
                    TreasuryHolding(
                        owner=owner,
                        token_account=account,
                        amount=TokenAmount(asset=asset, raw=raw),
                        evidence_ids=(ref.id,),
                    )
                )
    slot = slots[0] if len(set(slots)) == 1 else None
    completeness = HoldingsCompleteness.COMPLETE
    note = None
    if excluded:
        completeness = HoldingsCompleteness.FILTERED
        note = "See per-account exclusions."
    if slot is None or any(e.raw is None for e in excluded):
        completeness = HoldingsCompleteness.PARTIAL
        note = "Responses span slots or contain balances that cannot be fully read. See evidence and exclusions."
    return Inventory(
        snapshot=TreasurySnapshot(
            owner=owner,
            label="Finalized mainnet owner balances",
            as_of=now,
            slot=slot,
            completeness=completeness,
            excluded_note=note,
            holdings=tuple(holdings),
        ),
        evidence=tuple(refs),
        exclusions=tuple(excluded),
    )


def historical_inventory(
    api: Providers,
    owner: str,
    slot: int,
    token_accounts: tuple[str, ...] = (),
    *,
    native: bool = True,
) -> Inventory:
    """Reconstruct only named accounts at end of slot, including fees from failed transactions."""
    if len(set(token_accounts)) != len(token_accounts) or owner in token_accounts:
        raise ValueError("Duplicate historical accounts")
    cutoff = datetime.fromtimestamp(api.rpc("getBlockTime", [slot]), UTC)
    holdings = []
    refs = []
    excluded = []
    for address in ((owner,) if native else ()) + token_accounts:
        rows = api.rpc(
            "getTransactionsForAddress",
            [
                address,
                {
                    "sortOrder": "desc",
                    "limit": 1,
                    "transactionDetails": "full",
                    "encoding": "jsonParsed",
                    "commitment": "finalized",
                    "maxSupportedTransactionVersion": 0,
                    "filters": {"slot": {"lte": slot}},
                },
            ],
        )["data"]
        if not rows:
            raise ProviderError("No indexed history for requested account at cutoff")
        tx = rows[0]
        observed = datetime.fromtimestamp(tx["blockTime"], UTC)
        if tx["slot"] > slot or observed > cutoff:
            raise ProviderError("Archive returned a transaction beyond cutoff")
        keys = [k["pubkey"] for k in tx["transaction"]["message"]["accountKeys"]]
        i = keys.index(address)
        meta = tx["meta"]
        ref = evidence(
            SourceType.ONCHAIN_TRANSACTION,
            tx["transaction"]["signatures"][0],
            f"Finalized post-balance of {address}, latest indexed touch through slot {slot}",
            observed,
            tx["slot"],
            use="archive",
        )
        refs.append(ref)
        if address == owner:
            amount = TokenAmount(asset=SOL, raw=units(meta["postBalances"][i]))
        else:
            balances: list[dict[str, Any]] = [
                b for b in meta["postTokenBalances"] if b["accountIndex"] == i
            ]
            if len(balances) != 1 or balances[0]["owner"] != owner:
                raise ProviderError("Missing historical token balance for owner")
            b = balances[0]
            token = b["uiTokenAmount"]
            raw = units(token["amount"])
            asset = verified(b["mint"], token["decimals"], b["programId"])
            if asset is None:
                excluded.append(
                    Exclusion(
                        account=address,
                        mint=b["mint"],
                        raw=raw,
                        reason="Unverified historical mint",
                        evidence_id=ref.id,
                    )
                )
                continue
            amount = TokenAmount(asset=asset, raw=raw)
        holdings.append(
            TreasuryHolding(
                owner=owner,
                token_account=None if address == owner else address,
                amount=amount,
                evidence_ids=(ref.id,),
            )
        )
    return Inventory(
        snapshot=TreasurySnapshot(
            owner=owner,
            label="Archived account post-balances",
            slot=slot,
            as_of=cutoff,
            holdings=tuple(holdings),
            completeness=HoldingsCompleteness.PARTIAL,
            excluded_note="Only named accounts reconstructed. Token transfer restrictions and other holdings are unknown.",
        ),
        evidence=tuple(refs),
        exclusions=tuple(excluded),
    )

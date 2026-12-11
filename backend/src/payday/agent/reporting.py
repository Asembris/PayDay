"""Build report material from existing M2–M4 tools and replay their calculations for audit."""

import json
from collections.abc import Callable

from payday.agent.budget import AgentLimitError
from payday.agent.contracts import Claim, ClaimSection, Exhibit, InvestigationReport, Verdict
from payday.agent.tools import Toolkit
from payday.contracts import DraftPurpose, Readiness
from payday.funding import evaluate
from payday.simulation import INDEPENDENT_ONLY, VerifiedEffects, reconcile
from payday.transaction_tools import PreparationError, Prepared, build_drafts, validate_plan


def compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def receipt_effects(t: Toolkit) -> tuple[VerifiedEffects | None, str | None]:
    """Rebuild the message, recheck the quote at the bank observation and derive account deltas."""
    assert t.sim and t.prepared and t.inputs and t.plan
    p = Prepared.model_validate_json(t.prepared.model_dump_json())
    if t.case or p.plan != t.plan or p.plan.policy != t.req.policy:
        raise AgentLimitError("Draft policy, plan or replay boundary mismatch")
    checks = t.sim.checks
    if len(checks) > len(p.drafts):
        raise AgentLimitError("Unexpected simulation receipts")
    last = None
    previous_slot = json.loads(p.block.response_json)["context"]["slot"]
    for i, c in enumerate(checks):
        d = p.drafts[i]
        raw = json.loads(c.rpc.response_json)
        if (
            c.draft_id != d.id
            or c.simulation.slot != raw["context"]["slot"]
            or c.simulation.simulated_at != c.rpc.observed_at
            or raw["context"]["slot"] < previous_slot
        ):
            raise AgentLimitError("Receipt identity or bank slot mismatch")
        previous_slot = raw["context"]["slot"]
        # Integrity validation covers request/response digests even for a failed check.
        for receipt in (c.rpc, c.account_read, c.rent_read):
            if receipt:
                type(receipt).model_validate_json(receipt.model_dump_json())
        try:
            q = validate_plan(t.inputs, t.plan, c.rpc.observed_at)
            if (
                build_drafts(
                    t.inputs, t.plan, q, p.builder, p.tables, p.block, p.additional_builders
                )
                != p.drafts
            ):
                raise AgentLimitError("Unsigned message differs from captured instructions")
            last = reconcile(t.inputs, t.plan, d, q, c.rpc, c.account_read, c.rent_read)
            if not c.simulation.succeeded or last != c.effects:
                raise AgentLimitError(
                    "Reported effects contradict the underlying simulation receipts"
                )
        except PreparationError as exc:
            if i != len(checks) - 1 or c.blocked_code != exc.code or c.effects is not None:
                raise AgentLimitError("Simulation rejection does not match the receipt") from exc
            return None, str(exc)
    if (
        len(checks) == len(p.drafts)
        and all(d.purpose == DraftPurpose.FUNDING_SWAP for d in p.drafts)
        and t.sim.evidence_scope == "independent_swap_diagnostics"
    ):
        return None, INDEPENDENT_ONLY
    if len(checks) != len(p.drafts) or p.drafts[-1].purpose != DraftPurpose.OBLIGATION_PAYMENT:
        raise AgentLimitError("No complete atomic payment receipt")
    return last, None


type AddClaim = Callable[[str, ClaimSection, str, tuple[str, ...], object], None]


def funding_material(t: Toolkit, audit: bool, add: AddClaim) -> Readiness:
    x, plan = t.inputs, t.plan
    assert x and plan
    if x.policy != t.req.policy or (t.case and (x.inputs != t.case or x.markets or x.quotes)):
        raise AgentLimitError("Funding inputs violate policy or replay scope")
    if t.inv and x.inputs.treasury != t.inv.snapshot:
        raise AgentLimitError("Funding inventory differs from the original treasury read")
    if t.req.payment:
        objective = t.req.payment
        obligations = x.inputs.obligations
        if len(obligations) != 1 or not (
            x.inputs.treasury.owner == objective.treasury
            and obligations[0].status.value == "hypothetical"
            and obligations[0].settlement_asset.symbol == objective.symbol
            and obligations[0].amount == objective.amount
            and obligations[0].due_at == objective.deadline
            and obligations[0].payee.address == objective.payee
        ):
            raise AgentLimitError("Payment inputs differ from the original objective")
    if audit:
        plan = evaluate(x.inputs, t.mode, t.req.policy, markets=x.markets, quotes=x.quotes)
    i = x.inputs
    holdings = [
        (h.amount.asset.symbol, h.amount.asset.mint, h.amount.raw, h.evidence_ids)
        for h in i.treasury.holdings
    ]
    terms = [
        dict(
            id=o.id,
            status=o.status.value,
            denomination=o.denomination.value,
            denomination_asset=o.denomination_asset.symbol if o.denomination_asset else None,
            amount=str(o.amount),
            settlement=o.settlement_asset.symbol,
            mint=o.settlement_asset.mint,
            pricing=o.pricing_rule.value,
            payee=o.payee.address,
            deadline=o.due_at or o.due_condition,
            refs=o.evidence_ids,
        )
        for o in i.obligations
    ]
    proof = dict(
        cutoff=i.as_of,
        completeness=i.treasury.completeness.value,
        holdings=holdings,
        obligations=terms,
        policy=t.req.policy.model_dump(mode="json"),
        funding_legs=[
            dict(
                action=leg.action.value,
                input_raw=leg.source.raw,
                input_mint=leg.source.asset.mint,
                output_floor_raw=leg.min_output.raw,
                output_mint=leg.min_output.asset.mint,
                quote=leg.quote_evidence_id,
            )
            for leg in plan.legs
        ],
        quote_captures=[
            dict(
                id=q.evidence.id,
                sha256=q.capture.response_sha256,
                slot=q.quote.context_slot,
                block_time=q.quote.observed_at,
                received_at=q.capture.received_at,
                checked_at=q.checked_at,
                input_mint=q.capture.request.input_mint,
                output_mint=q.capture.request.output_mint,
                input_raw=q.quote.input.raw,
                minimum_raw=q.quote.min_output.raw,
            )
            for q in x.quotes
        ],
        readiness=plan.readiness.value,
        requirements=[
            (v.asset.symbol, v.asset.mint, v.raw, v.asset.decimals) for v in plan.requirements
        ],
        fee_allowance_lamports=plan.fee_budget_lamports,
    )
    add(
        "funding",
        "verdict",
        f"Funding assessment at {i.as_of.isoformat()} is {plan.readiness.value}.",
        plan.evidence_ids,
        proof,
    )
    if plan.requirements:
        add(
            "required",
            "outcome",
            "Resolved settlement requirement: "
            + ", ".join(f"{v.ui} {v.asset.symbol}" for v in plan.requirements)
            + ".",
            tuple(k for o in i.obligations for k in o.evidence_ids),
            dict(obligations=terms, calculated=proof["requirements"]),
        )
    if plan.readiness not in (Readiness.READY, Readiness.READY_WITH_SWAP):
        failed = list(dict.fromkeys(f.detail for f in plan.findings if not f.passed))
        gaps = [
            f"{v.raw} {v.asset.symbol} base units"
            for v in (*plan.shortfalls, *plan.constraint_shortfalls)
        ]
        add(
            "constraints",
            "blocker",
            " | ".join(failed + [f"Uncovered {v}" for v in gaps]) or "Coverage remains unresolved.",
            plan.evidence_ids,
            dict(
                calc_findings=failed,
                gaps=gaps,
                holdings=holdings,
                fee_budget=plan.fee_budget_lamports,
                cutoff=i.as_of,
                quote_captures=proof["quote_captures"],
                obligations=terms,
                liquidity=[r.model_dump(mode="json") for r in i.historical_quotes],
                redemption_terms=[r.model_dump(mode="json") for r in i.staking_redemptions],
            ),
        )
    return plan.readiness


def comparison_material(t: Toolkit, add: AddClaim) -> None:
    assert t.packet
    # Select only a compared passage. The primary exhibits come directly from the pinned revision
    # and decoded chain records, independently of the comparison tool's narrative.
    packet = t.packet
    comparisons = [o for o in t.observations.values() if o.kind == "comparison"]
    for obs in comparisons:
        m = next(
            (m for m in packet.mentions if m.amount is not None and m.excerpt in obs.text), None
        )
        if not m:
            continue
        if packet.payload:
            ix = next((a for a in packet.payload.instructions if a.kind == "native_transfer"), None)
            if not ix or m.asset == "SOL":
                continue
            add(
                "terms",
                "finding",
                f"The forum passage mentions {m.amount} {m.asset}. The inserted payload specifies a native SOL transfer.",
                (packet.forum.id, packet.payload.evidence.id),
                dict(
                    excerpt=m.excerpt,
                    instruction=ix.model_dump(mode="json"),
                    proposal=packet.payload.proposal,
                ),
            )
        elif packet.vault_balance:
            v = packet.vault_balance
            add(
                "terms",
                "finding",
                f"The forum passage mentions {m.amount} {m.asset}. The separate vault held {v.ui} {v.asset.symbol} at the recorded slot.",
                (packet.forum.id, *(e.id for e in packet.vault_evidence)),
                dict(
                    excerpt=m.excerpt,
                    account=packet.vault_account,
                    slots=[e.slot for e in packet.vault_evidence],
                    balance=v.model_dump(mode="json"),
                ),
            )
        break


def simulation_material(t: Toolkit, audit: bool, add: AddClaim) -> bool:
    x, plan = t.inputs, t.plan
    assert t.sim and t.prepared and x and plan
    check = t.sim.checks[-1]
    effect, reason = receipt_effects(t) if audit else (check.effects, check.blocked_reason)
    if not audit and t.sim.evidence_scope == "independent_swap_diagnostics" and effect is not None:
        effect, reason = None, INDEPENDENT_ONLY
    receipt_ids = tuple(r.sha256 for r in (check.rpc, check.account_read, check.rent_read) if r)
    raw = json.loads(check.rpc.response_json)
    witness = dict(
        slot=raw["context"]["slot"],
        error=raw["value"]["err"],
        fee=raw["value"].get("fee"),
        recipient=x.inputs.obligations[0].payee.address,
        authorized=False,
        executed=False,
    )
    if effect:
        asset = plan.requirements[0].asset
        witness.update(
            asset=asset.model_dump(mode="json"),
            effects=effect.model_dump(mode="json"),
            # Include the bank rows for monitored accounts alongside the independent calculation.
            bank_balances=[
                {
                    "account": b.account,
                    "pre_lamports": raw["value"]["preBalances"][
                        t.prepared.drafts[-1].account_keys.index(b.account)
                    ],
                    "post_lamports": raw["value"]["postBalances"][
                        t.prepared.drafts[-1].account_keys.index(b.account)
                    ],
                }
                for b in effect.balances
            ],
            token_rows={
                k: [
                    row
                    for row in raw["value"].get(k, [])
                    if row.get("owner")
                    in {x.inputs.treasury.owner, *(o.payee.address for o in x.inputs.obligations)}
                ]
                for k in ("preTokenBalances", "postTokenBalances")
            },
            quote=[
                dict(
                    input=q.quote.input.model_dump(mode="json"),
                    minimum_output=q.quote.min_output.model_dump(mode="json"),
                    observed_at=q.quote.observed_at,
                    context_slot=q.quote.context_slot,
                    capture_sha256=q.capture.response_sha256,
                )
                for q in x.quotes
                if any(leg.quote_evidence_id == q.evidence.id for leg in plan.legs)
            ],
            quote_age_limit_seconds=x.policy.max_quote_age_seconds,
            observed_at=check.rpc.observed_at,
        )
        detail = f"Unsigned simulation at slot {check.simulation.slot} credited {effect.payment_raw} {asset.symbol} base units. Network fee {effect.network_fee_lamports} lamports, account rent {effect.account_rent_lamports} lamports."
        if effect.minimum_output_raw:
            detail += f" Simulated proceeds {effect.swap_output_raw} against minimum {effect.minimum_output_raw} {asset.symbol} base units."
        add("receipt", "outcome", detail, receipt_ids, witness)
        return True
    elif reason:
        add(
            "receipt",
            "blocker",
            f"Unsigned simulation rejected: {reason}",
            receipt_ids,
            dict(witness, reconciliation_error=reason),
        )
    return False


def material(
    t: Toolkit, *, audit: bool, stopped: bool = False
) -> tuple[InvestigationReport, tuple[Exhibit, ...]]:
    x, plan = t.inputs, t.plan
    claims: list[Claim] = []
    exhibits: list[Exhibit] = []

    def add(
        claim_id: str, section: ClaimSection, text: str, refs: tuple[str, ...], content: object
    ) -> None:
        exhibit = Exhibit(
            id="source." + claim_id, source_ids=tuple(dict.fromkeys(refs)), content=compact(content)
        )
        exhibits.append(exhibit)
        claims.append(Claim(id=claim_id, section=section, text=text, evidence_ids=(exhibit.id,)))

    scope = (
        "pinned_cutoff"
        if t.case
        else "hypothetical_payment"
        if t.req.payment
        else "live_investigation"
    )
    result: Verdict = "blocked"
    if x and plan:
        readiness = funding_material(t, audit, add)
        if t.case and readiness == Readiness.READY and not stopped:
            result = "ready_at_cutoff"
    elif t.inv or t.gov:
        if t.inv:
            snap = t.inv.snapshot
            add(
                "inventory",
                "finding",
                f"Inventory scope is {snap.completeness.value} for {snap.owner}.",
                tuple(e.id for e in t.inv.evidence),
                dict(
                    owner=snap.owner,
                    scope=snap.completeness.value,
                    holdings=[(h.amount.asset.symbol, h.amount.raw) for h in snap.holdings],
                ),
            )
        if t.gov:
            g = t.gov
            add(
                "governance",
                "finding",
                f"Proposal state is {g.proposal.state.value}.",
                (g.evidence.id,),
                dict(address=g.address, state=g.proposal.state.value),
            )
        if not stopped and (
            t.req.treasury
            or (
                t.gov
                and t.gov.proposal.state.value in ("Completed", "Cancelled", "Defeated", "Vetoed")
            )
        ):
            result = "investigated"
    if t.packet:
        comparison_material(t, add)
    if t.sim and t.prepared and x and plan:
        if simulation_material(t, audit, add) and not stopped:
            result = "verified_simulation"
    if claims and result == "blocked" and not any(c.section == "blocker" for c in claims):
        add(
            "incomplete",
            "blocker",
            "The investigation did not establish a complete payment verdict.",
            exhibits[0].source_ids,
            dict(terminal_block=stopped, verified_payment=False),
        )
    if not claims:
        raise AgentLimitError("Insufficient source evidence for a material report")
    if result == "blocked":
        problems = " ".join(c.text.lower() for c in claims if c.section == "blocker")
        actions = []
        if "approval pending" in problems:
            actions.append(
                "Obtain the on-chain governance disposition and confirmed recipient addresses."
            )
        if "pricing rule" in problems:
            actions.append("Obtain the authorized USD settlement fixing and its observation time.")
        if "redemption" in problems:
            actions.append("Verify the redemption rate, fee and settlement timing at the cutoff.")
        if "fee budget" in problems:
            actions.append(
                "Establish the fee-paying SOL balance and actual costs against the existing policy."
            )
        if "quote" in problems and not t.case:
            actions.append(
                "Capture a consistent fresh quote and reassess the same objective and policy."
            )
        next_actions = tuple(
            actions or ["Resolve the listed constraints and obtain evidence before reassessment."]
        )
    elif result == "verified_simulation":
        next_actions = (
            "Seek governance authorization and refresh live evidence before any payment.",
        )
    else:
        next_actions = ("Review the recorded evidence before any live payment decision.",)
    return InvestigationReport(
        scope=scope, verdict=result, claims=tuple(claims), next_actions=next_actions
    ), tuple(exhibits)

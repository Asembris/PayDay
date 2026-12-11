"""Pure, bounded funding search. Inputs contain no held-out outcomes or provider clients."""

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import combinations
from urllib.parse import urlsplit

from payday.contracts import (
    Asset,
    CaseInputs,
    CaseMode,
    Denomination,
    FundingLeg,
    FundingPlan,
    LegAction,
    ObligationStatus,
    PolicyFinding,
    PricingRule,
    QuoteRead,
    Readiness,
    SourceType,
    TokenAmount,
    TreasuryPolicy,
)
from payday.contracts.treasury import HoldingsCompleteness
from payday.funding_market import FundingMarket
from payday.integrations.assets import ASSETS, SOL, require_asset
from payday.money import money_context


def amount(asset: Asset, raw: int) -> TokenAmount:
    return TokenAmount(asset=asset, raw=raw)


def amounts(values: Counter[Asset]) -> tuple[TokenAmount, ...]:
    return tuple(amount(a, values[a]) for a in sorted(values, key=lambda a: a.symbol) if values[a])


def evaluate(
    inputs: CaseInputs,
    mode: CaseMode,
    policy: TreasuryPolicy,
    *,
    markets: tuple[FundingMarket, ...] = (),
    quotes: tuple[QuoteRead, ...] = (),
) -> FundingPlan:
    """Evaluate simultaneous obligations against a single inventory at an explicit cutoff."""
    with localcontext(money_context()):
        return _evaluate(
            CaseInputs.model_validate_json(inputs.model_dump_json()),
            mode,
            TreasuryPolicy.model_validate_json(policy.model_dump_json()),
            markets,
            quotes,
        )


def _evaluate(
    inputs: CaseInputs,
    mode: CaseMode,
    policy: TreasuryPolicy,
    markets: tuple[FundingMarket, ...],
    quotes: tuple[QuoteRead, ...],
) -> FundingPlan:
    cutoff = inputs.as_of
    snapshot = inputs.treasury
    findings: list[PolicyFinding] = []
    blockers: list[str] = []
    refs = {e.id for e in inputs.evidence}
    evidence = {e.id: e for e in inputs.evidence}

    def record(rule: str, passed: bool, detail: str) -> None:
        findings.append(PolicyFinding(rule=rule, passed=passed, detail=detail))

    mode = CaseMode(mode)
    if mode == CaseMode.REPLAY and (
        markets
        or quotes
        or any(
            e.use == "live" or e.source_type == SourceType.LIQUIDITY_API for e in inputs.evidence
        )
    ):
        raise ValueError("Replay accepts only point-in-time case evidence")
    if (markets or quotes) and any(
        evidence[ref].use != "live" for h in snapshot.holdings for ref in h.evidence_ids
    ):
        raise ValueError("Live funding observations require a live inventory")
    if any(
        evidence[ref].use == "live"
        and cutoff - evidence[ref].observed_at
        > timedelta(seconds=policy.max_observation_age_seconds)
        for h in snapshot.holdings
        for ref in h.evidence_ids
    ):
        blockers.append("treasury holding observation is stale")
    if cutoff - snapshot.as_of > timedelta(seconds=policy.max_observation_age_seconds):
        blockers.append("treasury snapshot is stale")
    balances: Counter[Asset] = Counter()
    accounts: set[str] = set()
    for h in snapshot.holdings:
        require_asset(h.amount.asset)
        if not any(
            evidence[ref].source_type
            in (SourceType.ONCHAIN_ACCOUNT, SourceType.ONCHAIN_TRANSACTION)
            for ref in h.evidence_ids
        ):
            blockers.append(f"{h.amount.asset.symbol} holding lacks on-chain balance evidence")
        account = h.token_account or h.owner
        if (
            account in accounts
            or h.owner != snapshot.owner
            or h.amount.asset.is_native_sol != (h.token_account is None)
        ):
            raise ValueError("Duplicate or inconsistent treasury account")
        accounts.add(account)
        balances[h.amount.asset] += h.amount.raw
    reserves: Counter[Asset] = Counter()
    for r in policy.reserves:
        require_asset(r.asset)
        if r.asset in reserves:
            raise ValueError("Duplicate reserve")
        reserves[r.asset] = r.raw
    for limit in policy.spending_limits:
        require_asset(limit.asset)
    if len({v.asset for v in policy.spending_limits}) != len(policy.spending_limits):
        raise ValueError("Duplicate spending limit")
    book: dict[Asset, FundingMarket] = {}
    for item in (*[r for m in markets for r in m.refs], *[q.evidence for q in quotes]):
        if item.id in evidence and evidence[item.id] != item:
            raise ValueError("Conflicting evidence with the same ID")
        evidence[item.id] = item
    for market in markets:
        market = FundingMarket.model_validate_json(market.model_dump_json())
        if market.asset in book:
            raise ValueError("Duplicate funding market")
        book[market.asset] = market
        refs.update(r.id for r in market.refs)
    needs, protocol, ids, active = _resolve_obligations(inputs, policy, book, blockers, record)
    candidates, unknown, policy_rejected = _validate_quotes(
        inputs, policy, quotes, needs, book, refs, blockers, record
    )
    allocation, rejections = _allocate(
        needs, protocol, active, balances, reserves, candidates, policy, book, cutoff
    )
    best_legs, best_gaps, best_fee, winning = (
        allocation.legs,
        allocation.gaps,
        allocation.fees,
        allocation.selected,
    )
    for rejection in rejections:
        record(rejection.rule, False, rejection.detail)
    for read in candidates:
        chosen = read.quote.evidence_id in winning
        record(
            read.quote.evidence_id,
            chosen,
            "selected guaranteed proceeds" if chosen else "unused after bounded allocation search",
        )
    for leg in best_legs:
        if leg.action == LegAction.SWAP:
            source_market = book[leg.source.asset]
            record(
                "swap_valuation",
                True,
                f"{leg.source.raw} {leg.source.asset.symbol} base units at upper USD {source_market.high}, estimated cost USD {leg.source.ui * source_market.high}; guaranteed {leg.min_output.raw} {leg.min_output.asset.symbol} base units; source volume/depth ceiling USD {source_market.capacity(policy)}",
            )
    for why in blockers:
        record("evidence", False, why)
    if blockers or (best_gaps and unknown):
        verdict = Readiness.UNDETERMINED
    elif allocation.feasible and not best_gaps:
        verdict = (
            Readiness.READY_WITH_SWAP
            if winning
            else Readiness.READY_WITH_REDEMPTION
            if protocol
            else Readiness.READY
        )
    elif policy_rejected or any(
        r.rule in {"market_capacity", "source_share", "spend_limit"} for r in rejections
    ):
        verdict = Readiness.AT_RISK
    elif snapshot.completeness == HoldingsCompleteness.PARTIAL:
        verdict = Readiness.UNDETERMINED
    elif (
        best_gaps
        and not any(
            raw
            > needs[asset]
            + (active * policy.fee_budget_lamports_per_operation if asset == SOL else 0)
            for asset, raw in balances.items()
        )
        and (
            any(needs[a] > balances[a] for a in needs)
            or balances[SOL] < needs[SOL] + active * policy.fee_budget_lamports_per_operation
        )
    ):
        verdict = Readiness.INSUFFICIENT
    elif policy.min_post_payment_reserve_usd and any(
        a not in book or book[a].check(cutoff, policy) for a, raw in balances.items() if raw
    ):
        verdict = Readiness.UNDETERMINED
    elif any(r.rule in {"reserve", "source_share", "market_capacity"} for r in rejections) or (
        best_gaps and any(reserves.values())
    ):
        verdict = Readiness.AT_RISK
    else:
        verdict = Readiness.UNDETERMINED
    if best_gaps and not candidates:
        record(
            "coverage", False, "No admissible captured conversion covers the residual requirement"
        )
    return FundingPlan(
        obligation_ids=tuple(sorted(ids)),
        policy=policy,
        computed_at=cutoff,
        readiness=verdict,
        available=amounts(balances),
        requirements=amounts(needs),
        legs=best_legs,
        shortfalls=amounts(best_gaps),
        fee_budget_lamports=best_fee,
        constraint_shortfalls=amounts(allocation.constraint_gaps),
        findings=tuple(findings),
        assumptions=(
            f"Reserve {policy.fee_budget_lamports_per_operation} lamports per payment and conversion; actual transaction fees require later verification.",
        ),
        evidence_ids=tuple(sorted(refs)),
    )


type MarketBook = dict[Asset, FundingMarket]
type Record = Callable[[str, bool, str], None]


def _resolve_obligations(
    inputs: CaseInputs,
    policy: TreasuryPolicy,
    book: MarketBook,
    blockers: list[str],
    record: Record,
) -> tuple[Counter[Asset], list[FundingLeg], set[str], int]:
    cutoff = inputs.as_of
    by_id = {e.id: e for e in inputs.evidence}
    needs: Counter[Asset] = Counter()
    protocol: list[FundingLeg] = []
    ids: set[str] = set()
    active = 0
    for o in sorted(inputs.obligations, key=lambda o: (o.due_at is None, o.due_at or cutoff, o.id)):
        if o.id in ids:
            raise ValueError("Duplicate obligation")
        ids.add(o.id)
        a = o.settlement_asset
        require_asset(a)
        cited = [by_id[ref] for ref in o.evidence_ids]
        if o.status in (ObligationStatus.APPROVED, ObligationStatus.REJECTED) and not any(
            e.source_type == SourceType.ONCHAIN_PROPOSAL for e in cited
        ):
            blockers.append(f"{o.id}: governance status lacks on-chain proposal evidence")
        if o.status == ObligationStatus.EXECUTED and not any(
            e.source_type == SourceType.ONCHAIN_TRANSACTION and e.locator == o.execution_signature
            for e in cited
        ):
            blockers.append(f"{o.id}: executed status lacks the cited settlement transaction")
        if o.status in (ObligationStatus.EXECUTED, ObligationStatus.REJECTED):
            record(o.id, True, f"{o.status}: excluded from outstanding payments")
            continue
        active += 1
        issues = []
        if o.status == ObligationStatus.PROPOSED:
            issues.append("governance approval pending")
        if not o.payee.address:
            issues.append("payee address missing")
        if (o.due_at and o.due_at < cutoff) or not (o.due_at or o.due_condition):
            issues.append("deadline elapsed or unspecified")
        raw = 0
        if o.denomination_asset:
            require_asset(o.denomination_asset)
            units = Fraction(o.amount) * 10**o.denomination_asset.decimals
            terms = [
                r
                for r in inputs.staking_redemptions
                if r.input.asset == o.denomination_asset == ASSETS["JitoSOL"]
                and r.net_output.asset == SOL
                and by_id[r.rate_evidence_id].source_type == SourceType.ONCHAIN_ACCOUNT
                and by_id[r.rate_evidence_id].locator == r.stake_pool
                and by_id[r.rate_evidence_id].observed_at == r.observed_at
                and r.input.raw == units
                and r.net_output.asset == a
                and cutoff - r.observed_at <= timedelta(seconds=policy.max_observation_age_seconds)
                and r.available_at <= (o.due_at or cutoff)
            ]
            if len(terms) != 1:
                issues.append("missing unambiguous redemption rate, fee and timely net proceeds")
            else:
                term = terms[0]
                raw = term.net_output.raw
                protocol.append(
                    FundingLeg(
                        action=LegAction.REDEEM,
                        source=term.input,
                        expected_output=term.net_output,
                        min_output=term.net_output,
                        redemption=term,
                    )
                )
        elif o.denomination == Denomination.TOKEN:
            units = Fraction(o.amount) * 10**a.decimals
            if units.denominator != 1:
                issues.append("token amount has fractional base units")
            else:
                raw = int(units)
        else:
            market = book.get(a)
            if o.pricing_rule not in (
                PricingRule.SPOT_AT_SETTLEMENT,
                PricingRule.TWAP_7D_AT_SETTLEMENT,
            ):
                issues.append("USD settlement pricing rule unspecified")
            elif not market or market.check(cutoff, policy) or o.due_at != cutoff:
                issues.append("settlement fixing unavailable at required time")
            else:
                price = (
                    market.spot_usd
                    if o.pricing_rule == PricingRule.SPOT_AT_SETTLEMENT
                    else market.history.twap_7d_usd
                )
                requirement = (
                    Fraction(o.amount)
                    * (1 + Fraction(policy.usd_buffer_for_usd_obligations))
                    * 10**a.decimals
                    / Fraction(price)
                )
                raw = -(-requirement.numerator // requirement.denominator)
                record(
                    o.id,
                    True,
                    f"{o.amount} USD at {price} USD/{a.symbol} with buffer {policy.usd_buffer_for_usd_obligations}",
                )
        if raw:
            needs[a] += raw
            record(
                o.id,
                True,
                f"{raw} {a.symbol} base units due {o.due_at or o.due_condition}; {o.status}",
            )
        for issue in issues:
            blockers.append(f"{o.id}: {issue}")
    if len({leg.redemption.evidence_ids for leg in protocol if leg.redemption}) != len(protocol):
        blockers.append("redemption evidence reused across obligations")
    if not active:
        blockers.append("no outstanding obligations")
    if inputs.historical_quotes:
        record("historical_liquidity", False, "No executable historical DEX quote available")

    return needs, protocol, ids, active


def _route_reconciles(read: QuoteRead) -> bool:
    # ExactIn routes may split across pools. All intermediate token flows must cancel.
    q = read.quote
    request = read.capture.request
    flows: Counter[str] = Counter()
    reachable = {request.input_mint}
    for step in q.route:
        swap = step.swap
        if swap.input_raw <= 0 or swap.output_raw <= 0 or swap.input_mint not in reachable:
            return False
        flows[swap.input_mint] -= swap.input_raw
        flows[swap.output_mint] += swap.output_raw
        reachable.add(swap.output_mint)
    return flows == Counter({request.input_mint: -q.input.raw, request.output_mint: q.output.raw})


def _validate_quotes(
    inputs: CaseInputs,
    policy: TreasuryPolicy,
    quotes: tuple[QuoteRead, ...],
    needs: Counter[Asset],
    book: MarketBook,
    refs: set[str],
    blockers: list[str],
    record: Record,
) -> tuple[list[QuoteRead], bool, bool]:
    cutoff = inputs.as_of
    candidates: list[QuoteRead] = []
    unknown = False
    policy_rejected = False
    for read in sorted(quotes, key=lambda r: r.capture.response_sha256):
        try:
            read = QuoteRead.model_validate_json(read.model_dump_json())
        except ValueError:
            blockers.append("quote capture failed integrity verification")
            continue
        q = read.quote
        require_asset(q.input.asset)
        require_asset(q.output.asset)
        refs.add(q.evidence_id)
        if urlsplit(read.capture.request.endpoint).netloc not in {"lite-api.jup.ag", "api.jup.ag"}:
            blockers.append("quote capture is not from a supported Jupiter endpoint")
            continue
        if read.evidence.observed_at > read.capture.received_at:
            blockers.append("quote block observation postdates response")
            continue
        if not needs[q.output.asset]:
            continue
        src, dst = book.get(q.input.asset), book.get(q.output.asset)
        if (
            not read.fresh
            or read.checked_at > cutoff
            or not q.is_fresh(cutoff, policy.max_quote_age_seconds)
            or (inputs.as_of_slot is not None and q.context_slot > inputs.as_of_slot)
        ):
            record(q.evidence_id, False, "stale or future quote")
            unknown = True
            continue
        if not src or not dst:
            record(q.evidence_id, False, "missing market observation")
            unknown = True
            continue
        market_issue = src.check(cutoff, policy) or dst.check(cutoff, policy)
        if market_issue:
            record(q.evidence_id, False, market_issue)
            unknown = True
            continue
        cost = q.input.ui * src.high
        floor_value = q.min_output.ui * dst.low
        if q.platform_fee and (q.platform_fee.amount_raw or q.platform_fee.bps):
            issue = "unrequested Jupiter platform fee"
        elif not _route_reconciles(read):
            blockers.append("captured route flows contradict the quoted input or output")
            continue
        elif q.input.raw <= 0 or q.output.raw <= 0 or q.min_output.raw <= 0:
            issue = "non-positive quote proceeds"
        elif q.price_impact > policy.max_price_impact or q.slippage_bps > policy.max_slippage_bps:
            issue = "price impact or slippage limit"
        elif q.min_output.raw < q.output.raw * (10000 - q.slippage_bps) // 10000:
            issue = "minimum proceeds inconsistent with slippage"
        elif floor_value < cost * (1 - policy.max_market_deviation):
            issue = f"minimum proceeds USD {floor_value} below cost tolerance on {cost}"
        else:
            candidates.append(read)
            continue
        policy_rejected = True
        record(q.evidence_id, False, issue)
    if len(candidates) > 12:
        blockers.append("candidate search bound exceeded")
        candidates = []

    return candidates, unknown, policy_rejected


@dataclass
class Allocation:
    gaps: Counter[Asset]
    legs: tuple[FundingLeg, ...] = ()
    fees: int = 0
    selected: tuple[str, ...] = ()
    feasible: bool = False
    constraint_gaps: Counter[Asset] = field(default_factory=Counter)


def _allocate(
    needs: Counter[Asset],
    protocol: list[FundingLeg],
    active: int,
    balances: Counter[Asset],
    reserves: Counter[Asset],
    candidates: list[QuoteRead],
    policy: TreasuryPolicy,
    book: MarketBook,
    cutoff: datetime,
) -> tuple[Allocation, list[PolicyFinding]]:
    # Try direct settlement first. Within the smallest covering leg count choose lowest USD cost.
    best_rank: tuple[int, Fraction, Decimal, tuple[str, ...]] | None = None
    best = Allocation(needs.copy())
    rejected: list[PolicyFinding] = []
    limits = {cap.asset: cap.raw for cap in policy.spending_limits}
    for count in range(len(candidates) + 1):
        for subset in combinations(candidates, count):
            fee = (active + len(protocol) + count) * policy.fee_budget_lamports_per_operation
            remaining = balances.copy()
            remaining.subtract(reserves)
            remaining[SOL] -= fee
            legs = list(protocol)
            sold: Counter[Asset] = Counter()
            paid: Counter[Asset] = Counter()
            usage: dict[Asset, Decimal] = defaultdict(Decimal)
            pools: set[str] = set()
            violations: list[tuple[str, str]] = []
            cost_usd = Decimal(0)
            for leg in protocol:
                remaining[leg.source.asset] -= leg.source.raw
                sold[leg.source.asset] += leg.source.raw
                paid[leg.min_output.asset] += leg.min_output.raw
            # Allocate settlement assets before making them available to alternative routes.
            for a, n in sorted(needs.items(), key=lambda pair: pair[0].symbol):
                existing = min(max(0, remaining[a]), max(0, n - paid[a]))
                if a in limits:
                    fee_draw = fee if a == SOL else 0
                    existing = min(existing, max(0, limits[a] - sold[a] - fee_draw - paid[a]))
                if existing:
                    v = amount(a, existing)
                    legs.append(
                        FundingLeg(
                            action=LegAction.USE_EXISTING, source=v, expected_output=v, min_output=v
                        )
                    )
                    remaining[a] -= existing
                    paid[a] += existing
            for read in subset:
                q = read.quote
                src, dst = q.input.asset, q.output.asset
                route = {step.swap.amm_key for step in q.route}
                if route & pools:
                    violations.append(("route_overlap", "overlapping route liquidity"))
                pools.update(route)
                remaining[src] -= q.input.raw
                sold[src] += q.input.raw
                paid[dst] += q.min_output.raw
                cost_usd += q.input.ui * book[src].high
                usage[src] += q.input.ui * book[src].high
                usage[dst] += q.output.ui * book[dst].high
                legs.append(
                    FundingLeg(
                        action=LegAction.SWAP,
                        source=q.input,
                        expected_output=q.output,
                        min_output=q.min_output,
                        quote_evidence_id=q.evidence_id,
                        quote_observed_at=q.observed_at,
                    )
                )
            for asset, maximum in limits.items():
                outflow = needs[asset] + sold[asset] + (fee if asset == SOL else 0)
                if outflow > maximum:
                    violations.append(
                        (
                            "spend_limit",
                            f"{asset.symbol} cumulative payment, conversion and fee outflow {outflow} exceeds {maximum} base units",
                        )
                    )
            if any(v < 0 for v in remaining.values()):
                violations.append(
                    (
                        "balance",
                        "insufficient observed balances for sources, reserves or SOL fee budget",
                    )
                )
            if any(n > balances[a] * policy.max_share_of_holding_sold for a, n in sold.items()):
                violations.append(("source_share", "cumulative source sale cap"))
            for a, used_usd in usage.items():
                cap = book[a].capacity(policy)
                if used_usd > cap:
                    violations.append(
                        (
                            "market_capacity",
                            f"{a.symbol} volume/pool cap USD {cap} below cumulative USD {used_usd}",
                        )
                    )
            if policy.min_post_payment_reserve_usd:
                # Reserve proof uses a conservative lower bound and ignores excess swap proceeds.
                value = sum(
                    (
                        amount(a, max(0, remaining[a] + reserves[a])).ui * m.low
                        for a, m in book.items()
                        if not m.check(cutoff, policy)
                    ),
                    Decimal(0),
                )
                if value < policy.min_post_payment_reserve_usd:
                    violations.append(("reserve", f"proven post-payment USD {value} below reserve"))
            keys = tuple(r.quote.evidence_id for r in subset)
            if violations:
                if not subset:
                    # Preserve provable direct coverage even when a separate fee/reserve is missing.
                    direct = tuple(leg for leg in legs if leg.action == LegAction.USE_EXISTING)
                    direct_paid = Counter({leg.source.asset: leg.source.raw for leg in direct})
                    best = Allocation(needs - direct_paid, direct, fee, constraint_gaps=-remaining)
                alternative = ", ".join(keys) or "direct settlement"
                for rule, why in violations:
                    rejected.append(
                        PolicyFinding(rule=rule, passed=False, detail=f"{alternative}: {why}")
                    )
                continue
            gaps = needs - paid
            # Rank partial results by number of fully covered assets, then fractional uncovered units.
            gap_fraction = sum((Fraction(v, needs[a]) for a, v in gaps.items()), Fraction(0))
            rank = (len(gaps), gap_fraction, cost_usd, keys)
            if best_rank is None or rank < best_rank:
                best_rank = rank
                best = Allocation(gaps, tuple(legs), fee, keys, True)
        if best.feasible and not best.gaps:
            break
    return best, rejected

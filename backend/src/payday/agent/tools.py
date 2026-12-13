"""Evidence-scoped actions for a single investigation. The planner supplies identifiers only."""

import hashlib
import json
import re
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal

from payday.agent.budget import AgentLimitError
from payday.agent.contracts import Decision, Investigation, Observation
from payday.agent.sources import LOCATORS, SourcePacket, read_sources
from payday.cases import load_cases
from payday.config import REPO_ROOT
from payday.contracts import (
    CaseInputs,
    CaseMode,
    Denomination,
    Evidence,
    FundingPlan,
    Obligation,
    ObligationStatus,
    Payee,
    QuoteRead,
    Readiness,
    SourceType,
    TokenAmount,
)
from payday.funding import evaluate
from payday.funding_market import FundingInputs, FundingMarket, capture_market, funding_quotes
from payday.integrations.assets import ASSETS, MINTS, SOL
from payday.integrations.governance import ProposalRead, current_proposal
from payday.integrations.provider import Providers
from payday.integrations.treasury import Inventory, inventory
from payday.simulation import INDEPENDENT_ONLY, SimulationReport, simulate
from payday.transaction_tools import Prepared, ata, prepare


class Toolkit:
    def __init__(self, req: Investigation, api: Providers):
        self.req, self.api = req, api
        self.case: CaseInputs | None = None
        self.mode = CaseMode.LIVE
        self.packet: SourcePacket | None = None
        self.owner = req.treasury or (req.payment.treasury if req.payment else None)
        self.inv: Inventory | None = None
        self.gov: ProposalRead | None = None
        self.bill: Obligation | None = None
        self.inputs: FundingInputs | None = None
        self.plan: FundingPlan | None = None
        self.attempts: list[FundingPlan] = []
        self.prepared: Prepared | None = None
        self.sim: SimulationReport | None = None
        self.markets: dict[str, FundingMarket] = {}
        self.quotes: dict[str, tuple[QuoteRead, ...]] = {}
        self.rejected: set[str] = set()
        self.called: Counter[str] = Counter()
        self.observations: dict[str, Observation] = {}
        self.refs: dict[str, Evidence] = {}
        self.failure: str | None = None
        self.source_blockers: list[str] = []
        self.diagnosed: str | None = None
        self.dirty = True
        if req.case_id:
            cases = load_cases()
            if req.case_id not in cases:
                raise AgentLimitError("Unknown pinned case")
            c = cases[req.case_id]
            # Only the input partition crosses this boundary. Drop authored narratives.
            i = c.inputs
            self.case = i.model_copy(
                update={
                    "notes": (),
                    "obligations": tuple(o.model_copy(update={"notes": ()}) for o in i.obligations),
                    "evidence": tuple(
                        e.model_copy(update={"description": e.source_type.value})
                        for e in i.evidence
                    ),
                }
            )
            self.mode = c.mode
            self.owner = i.treasury.owner
            if req.case_id in LOCATORS:
                self.packet = read_sources(req.case_id, i.as_of)

    def add(
        self,
        kind: str,
        text: str,
        refs: tuple[Evidence, ...] = (),
        asset: str | None = None,
        value: Decimal | None = None,
    ) -> Observation:
        for e in refs:
            if self.case and (
                e.observed_at > self.case.as_of
                or e.use in ("evaluation", "live")
                or (
                    self.case.as_of_slot is not None
                    and e.slot is not None
                    and e.slot > self.case.as_of_slot
                )
            ):
                raise AgentLimitError("Evidence violates the pinned cutoff")
            self.refs[e.id] = e
        obs = Observation(
            id=f"o{len(self.observations) + 1}",
            kind=kind,
            text=text,
            evidence_ids=tuple(e.id for e in refs),
            asset=asset,
            value=value,
        )
        self.observations[obs.id] = obs
        return obs

    def case_refs(self, ids: tuple[str, ...]) -> tuple[Evidence, ...]:
        assert self.case
        return tuple(e for e in self.case.evidence if e.id in ids)

    def menu(self) -> list[str]:
        actions = []
        if self.case or self.req.proposal:
            actions.append("governance")
        if self.owner:
            actions.append("treasury")
        if self.packet:
            actions.append("forum")
            if self.packet.payload:
                actions.append("payload")
            if self.packet.vault_balance:
                actions.extend(["external_vault", "proposal_index"])
        if (
            self.case
            and self.called["governance"]
            and self.called["treasury"]
            or self.inv
            and (self.req.payment or self.bill)
        ):
            if self.dirty:
                actions.append("funding")
        if self.inv:
            target = self.target if self.req.payment or self.bill else None
            for a in {v.asset.symbol for v in self.inv.totals if v.raw > 0} | (
                {target} if target else set()
            ):
                actions.append("market:" + a)
                if a != target and a in self.markets and target in self.markets and self.shortfall:
                    actions.append("quote:" + a)
        if (
            self.plan
            and not self.case
            and self.plan.readiness in (Readiness.READY, Readiness.READY_WITH_SWAP)
            and not self.dirty
            and not self.failure
            and not self.sim
        ):
            actions.append("simulate")
        if self.failure and self.failure != self.diagnosed:
            actions.append("diagnose")
        if self.called["forum"] and self.called["payload"]:
            actions.append("compare_payload")
        if (
            self.called["forum"]
            and self.called["external_vault"]
            and not any(o.kind == "comparison" for o in self.observations.values())
        ):
            for left in self.observations.values():
                for right in self.observations.values():
                    if (
                        left.kind == "forum_mention"
                        and left.value is not None
                        and right.kind == "external_balance"
                        and left.asset == right.asset
                    ):
                        actions.append(f"compare_balance:{left.id}:{right.id}")
        if (self.failure or self.called["compare"]) and not self.called["consult_astra"]:
            actions.append("consult_astra")
        pending_source = any(
            a in ("forum", "payload", "external_vault", "proposal_index", "compare_payload")
            or a.startswith("compare_balance:")
            for a in actions
            if not self.called[a]
        )
        if (
            (self.plan or self.inv and self.req.treasury or self.gov)
            and not pending_source
            and "diagnose" not in actions
        ):
            actions.append("finish")
        if self.case:
            if (
                not pending_source
                and self.plan
                and self.plan.readiness not in (Readiness.READY, Readiness.READY_WITH_SWAP)
                or self.failure
            ):
                actions.append("escalate")
        elif not self.failure or self.failure == self.diagnosed:
            actions.append("escalate")
        if not actions:
            actions.append("escalate")
        available = sorted(
            {
                a
                for a in actions
                if not self.called[a]
                or a == "diagnose"
                and self.failure != self.diagnosed
                or a == "funding"
                and self.dirty
                or a == "simulate"
                and self.called[a] < 2
            }
        )

        # A fresh funding plan needs its own receipt, even after an earlier simulation failed.
        if "simulate" in available and "finish" in available:
            available.remove("finish")
        return available or ["escalate"]

    @property
    def target(self) -> str:
        if self.req.payment:
            return self.req.payment.symbol
        assert self.bill
        return self.bill.settlement_asset.symbol

    @property
    def shortfall(self) -> int:
        if self.plan:
            return next((v.raw for v in self.plan.shortfalls if v.asset.symbol == self.target), 0)
        return 0

    def execute(self, d: Decision) -> None:
        action = d.action
        if action not in self.menu():
            raise AgentLimitError("Tool unavailable for this target or state")
        self.called[action] += 1
        if action == "treasury":
            if self.case:
                snap = self.case.treasury
                refs = self.case_refs(tuple(k for h in snap.holdings for k in h.evidence_ids))
            else:
                assert self.owner
                self.inv = inventory(self.api, self.owner)
                snap, refs = self.inv.snapshot, self.inv.evidence
            balances: Counter[str] = Counter()
            for h in snap.holdings:
                balances[h.amount.asset.symbol] += h.amount.raw
            self.add(
                "inventory",
                f"{snap.owner} {snap.completeness.value} holdings (base units) {dict(sorted(balances.items()))}",
                refs,
            )
        elif action == "governance":
            self.governance()
        elif action == "forum":
            assert self.packet
            for mention in self.packet.mentions:
                self.add(
                    "forum_mention",
                    mention.excerpt,
                    (self.packet.forum,),
                    mention.asset,
                    mention.amount,
                )
            self.add(
                "pricing_search",
                f"Forum fixing/price-rule keyword excerpts: {list(self.packet.pricing_excerpts)}",
                (self.packet.forum,),
            )
        elif action == "proposal_index":
            assert self.case
            path = REPO_ROOT / "docs/evidence/jito-onchain-proposals.json"
            rows = json.loads(path.read_bytes())
            stamp = datetime.fromisoformat(rows["captured_at"])
            if stamp > self.case.as_of or rows["proposal_count"] != len(rows["proposals"]):
                raise AgentLimitError("Unusable proposal index at cutoff")
            label = self.case.obligations[0].source_reference or ""
            number = re.search(r"JIP[- ]+(\d+)", label, re.I)
            if not number:
                raise AgentLimitError("No proposal number to match against census")
            matches = [
                r["name"]
                for r in rows["proposals"]
                if re.search(rf"\bJIP\s*[-:#]?\s*{number[1]}\b", r["name"], re.I)
            ]
            ref = Evidence(
                id="pinned.proposal.index",
                source_type=SourceType.ONCHAIN_PROPOSAL,
                description="Captured Jito proposal name index",
                locator=rows["program"],
                artifact="docs/evidence/jito-onchain-proposals.json",
                slot=rows["slot"],
                observed_at=stamp,
                retrieved_at=stamp,
                content_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                use="archive",
            )
            self.add(
                "governance_search",
                f"{len(matches)} name matches for {number[0]} among {len(rows['proposals'])} captured proposals; matches={matches}",
                (ref,),
            )
        elif action == "payload":
            assert self.packet and self.packet.payload
            p = self.packet.payload
            for ix in p.instructions:
                asset = SOL if ix.kind == "native_transfer" else MINTS.get(ix.mint or "")
                qty = (
                    TokenAmount(asset=asset, raw=ix.raw).ui
                    if asset and ix.raw is not None
                    else None
                )
                self.add(
                    "payload_transfer",
                    f"{ix.kind} from {ix.source} to {ix.destination}",
                    (p.evidence,),
                    asset.symbol if asset else None,
                    qty,
                )
        elif action == "external_vault":
            assert self.packet and self.packet.vault_balance
            v = self.packet.vault_balance
            self.add(
                "external_balance",
                f"Separate account {self.packet.vault_account}; excluded from treasury funds",
                self.packet.vault_evidence,
                v.asset.symbol,
                v.ui,
            )
        elif action == "compare_payload":
            for transfer in list(self.observations.values()):
                if transfer.kind != "payload_transfer" or transfer.value is None:
                    continue
                for term in list(self.observations.values()):
                    if (
                        term.kind == "forum_mention"
                        and term.value is not None
                        and transfer.value.quantize(term.value) == term.value
                    ):
                        self.compare(term, transfer)
        elif action.startswith("compare_balance:"):
            _, left, right = action.split(":")
            self.compare(self.observations[left], self.observations[right])
        elif action.startswith("market:"):
            symbol = action.split(":")[1]
            m = capture_market(self.api, ASSETS[symbol])
            self.markets[symbol] = m
            self.add(
                "market",
                f"{symbol} spot USD {m.spot_usd}, TWAP {m.history.twap_7d_usd}, trading cap USD {m.capacity(self.req.policy)}",
                m.refs,
            )
        elif action.startswith("quote:"):
            assert self.inv
            src = action.split(":")[1]
            v = next(a for a in self.inv.totals if a.asset.symbol == src)
            gap = self.shortfall
            quotes = funding_quotes(
                self.api,
                self.markets[self.target],
                TokenAmount(asset=ASSETS[self.target], raw=gap + (gap + 49) // 50),
                ((self.markets[src], v),),
                self.req.policy,
                # After a route rejection avoid writable intermediate accounts on the next source.
                direct_sources=frozenset({ASSETS[src]}) if self.rejected else frozenset(),
                require_consistent_time=True,
            )
            if not quotes:
                raise AgentLimitError("Source has no quote capacity within policy")
            self.quotes[src] = quotes
            for q in quotes:
                self.add(
                    "quote",
                    f"{src} input {q.quote.input.ui}, minimum {q.quote.min_output.ui} {self.target}, slippage {q.quote.slippage_bps} bps",
                    (q.evidence,),
                )
            self.dirty = True
            self.failure = None
        elif action == "funding":
            self.fund()
        elif action == "simulate":
            assert self.inputs and self.plan
            self.prepared = prepare(self.api, self.inputs, self.plan)
            self.sim = simulate(self.api, self.inputs, self.prepared)
            check = self.sim.checks[-1]
            effect = check.effects
            ref = self.receipt_ref(check.rpc.sha256, check.rpc.observed_at, check.simulation.slot)
            if effect and self.sim.verified:
                self.add(
                    "simulation",
                    f"Hypothetical={bool(self.req.payment)}. Payment {effect.payment_raw} {self.target} base units; proceeds {effect.swap_output_raw}, minimum {effect.minimum_output_raw}; network fee {effect.network_fee_lamports} and account rent {effect.account_rent_lamports} lamports. Unsigned, unauthorized, unexecuted.",
                    (ref,),
                )
            else:
                self.failure = (
                    f"{check.blocked_code}: {check.blocked_reason}"
                    if check.blocked_code
                    else INDEPENDENT_ONLY
                )
                self.add("simulation_rejection", self.failure, (ref,))
        elif action == "diagnose":
            self.diagnose()

    def governance(self) -> None:
        if self.case:
            for o in self.case.obligations:
                self.add(
                    "governance_terms",
                    f"{o.id}: {o.status.value}; {o.amount} {o.denomination.value}, settlement {o.settlement_asset.symbol}, pricing {o.pricing_rule.value}, payee {o.payee.address or 'unresolved'}",
                    self.case_refs(o.evidence_ids),
                )
            return
        assert self.req.proposal
        self.gov = current_proposal(self.api, self.req.proposal)
        p = self.gov
        self.add(
            "governance_status",
            f"{p.proposal.name}: {p.proposal.state.value}, {len(p.payloads)} payload accounts",
            (p.evidence,),
        )
        transfers = [(ix, row) for row in p.payloads for ix in row.instructions]
        if len(transfers) == 1:
            ix, row = transfers[0]
            if ix.kind == "native_transfer" and ix.source and ix.destination and ix.raw:
                self.owner = ix.source
                if (
                    p.proposal.state.value == "Succeeded"
                    and len(p.proposal.options) == 1
                    and row.option == 0
                    and p.proposal.options[0].transactions_count == 1
                    and p.proposal.options[0].transactions_executed == 0
                ):
                    self.bill = Obligation(
                        id=p.address,
                        title=p.proposal.name,
                        status=ObligationStatus.APPROVED,
                        denomination=Denomination.TOKEN,
                        amount=TokenAmount(asset=SOL, raw=ix.raw).ui,
                        settlement_asset=SOL,
                        payee=Payee(label="Payload recipient", address=ix.destination),
                        due_condition="at execution of the passed proposal",
                        evidence_ids=(p.evidence.id, row.evidence.id),
                    )
                self.add(
                    "payload_transfer",
                    f"Native transfer from {ix.source} to {ix.destination}",
                    (row.evidence,),
                    "SOL",
                    TokenAmount(asset=SOL, raw=ix.raw).ui,
                )

    def compare(self, a: Observation, b: Observation) -> None:
        if (
            a.kind != "forum_mention"
            or b.kind not in ("external_balance", "payload_transfer")
            or not a.asset
            or not b.asset
        ):
            raise AgentLimitError("Comparison needs a forum term and a primary chain observation")
        if b.kind == "external_balance" and (a.asset != b.asset or a.value is None):
            raise AgentLimitError("Vault comparison requires like-denominated amounts")
        refs = tuple(self.refs[i] for i in dict.fromkeys((*a.evidence_ids, *b.evidence_ids)))
        self.add(
            "comparison",
            f"Forum excerpt “{a.text}” mentions {a.value or ''} {a.asset}. {b.text}: {b.value} {b.asset}. "
            + (
                "Settlement assets differ."
                if a.asset != b.asset
                else "Payload rounds to the stated amount."
                if b.kind == "payload_transfer" and a.value != b.value
                else "Observed quantities differ."
                if a.value != b.value
                else "Observed terms agree."
            ),
            refs,
        )

    @staticmethod
    def receipt_ref(sha: str, stamp: datetime, slot: int) -> Evidence:
        return Evidence(
            id=f"simulation.{sha[:24]}",
            description="Unsigned simulation RPC receipt",
            locator=sha,
            content_sha256=sha,
            source_type=SourceType.SIMULATION_RPC,
            observed_at=stamp,
            retrieved_at=stamp,
            slot=slot,
            use="live",
        )

    def fund(self) -> None:
        if self.case:
            inputs = self.case
        else:
            assert self.inv
            now = datetime.now(UTC)
            refs = list(self.inv.evidence)
            if self.req.payment:
                objective = self.req.payment
                ref = Evidence(
                    id="user.payment",
                    source_type=SourceType.DERIVED,
                    description="Explicit hypothetical user payment",
                    derived_from=(refs[0].id,),
                    observed_at=now,
                    retrieved_at=now,
                )
                refs.append(ref)
                o = Obligation(
                    id="hypothetical-payment",
                    title="Hypothetical user payment",
                    status=ObligationStatus.HYPOTHETICAL,
                    amount=objective.amount,
                    denomination=Denomination.TOKEN,
                    settlement_asset=ASSETS[objective.symbol],
                    due_at=objective.deadline,
                    payee=Payee(address=objective.payee, label="Hypothetical recipient"),
                    evidence_ids=(ref.id,),
                )
            else:
                assert self.bill and self.gov
                o = self.bill
                refs.extend(
                    {
                        e.id: e
                        for e in (self.gov.evidence, *(r.evidence for r in self.gov.payloads))
                    }.values()
                )
            inputs = CaseInputs(
                as_of=now, obligations=(o,), treasury=self.inv.snapshot, evidence=tuple(refs)
            )
        self.inputs = FundingInputs(
            inputs=inputs,
            markets=tuple(self.markets.values()),
            quotes=tuple(
                q
                for group in self.quotes.values()
                for q in group
                if q.evidence.id not in self.rejected
            ),
            policy=self.req.policy,
        )
        self.plan = evaluate(
            inputs,
            self.mode,
            self.req.policy,
            markets=self.inputs.markets,
            quotes=self.inputs.quotes,
        )
        self.dirty = False
        self.sim = self.prepared = None
        self.failure = None
        p = self.plan
        self.attempts.append(p)
        evidence = {e.id: e for e in (*inputs.evidence, *self.refs.values())}
        self.add(
            "funding_verdict",
            f"{p.readiness.value}; shortfalls {[(v.asset.symbol, v.raw) for v in p.shortfalls]} base units; fee budget {p.fee_budget_lamports} lamports. "
            + " | ".join(f.detail for f in p.findings if not f.passed)[:1800],
            tuple(evidence[k] for k in p.evidence_ids if k in evidence),
        )

    def diagnose(self) -> None:
        self.diagnosed = self.failure
        if (
            self.sim
            and (check := self.sim.checks[-1]).blocked_code == "fee_budget"
            and self.prepared
        ):
            value = json.loads(check.rpc.response_json)["value"]
            keys = self.prepared.drafts[len(self.sim.checks) - 1].account_keys
            created = [
                (keys[i], post)
                for i, (pre, post) in enumerate(
                    zip(value["preBalances"], value["postBalances"], strict=True)
                )
                if pre == 0 and post > 0
            ]
            recipient = self.inputs.inputs.obligations[0].payee.address if self.inputs else None
            mint = ASSETS[self.target].mint
            recipient_created = bool(
                recipient and mint and any(key == ata(recipient, mint) for key, _ in created)
            )
            self.add(
                "cost_diagnosis",
                f"Runtime fee {value['fee']} lamports; newly funded accounts {created}; portfolio cost cap {self.prepared.plan.fee_budget_lamports} lamports. Recipient ATA creation observed={recipient_created}.",
                (self.receipt_ref(check.rpc.sha256, check.rpc.observed_at, check.simulation.slot),),
            )
        elif self.plan:
            ids = {leg.quote_evidence_id for leg in self.plan.legs if leg.quote_evidence_id}
            self.rejected.update(ids)
            self.dirty = bool(ids)
            self.add(
                "route_diagnosis",
                f"Rejected route evidence {sorted(ids)}. Re-evaluate remaining sources under unchanged policy.",
                tuple(self.refs[i] for i in ids if i in self.refs),
            )

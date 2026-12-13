"""External investigation request, tool observations and metered execution trace."""

from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from payday.agent.budget import Usage
from payday.contracts import Evidence, FundingPlan, QuoteRead, TreasuryPolicy
from payday.contracts.common import Frozen, SolanaAddress, UtcDatetime
from payday.funding_market import FundingInputs
from payday.simulation import SimulationReport
from payday.transaction_tools import Prepared


class PaymentObjective(Frozen):
    treasury: SolanaAddress
    payee: SolanaAddress
    symbol: Literal["SOL", "wSOL", "USDC", "JTO", "PYUSD", "JitoSOL"]
    amount: Decimal = Field(gt=0, max_digits=30, decimal_places=9)
    deadline: UtcDatetime
    hypothetical: Literal[True] = True

    @field_validator("amount", mode="before")
    @classmethod
    def _decimal_input(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("Supply payment amounts as integers or decimal strings")
        return value


class Investigation(Frozen):
    case_id: str | None = Field(None, min_length=1, max_length=100)
    treasury: SolanaAddress | None = None
    proposal: SolanaAddress | None = None
    payment: PaymentObjective | None = None
    policy: TreasuryPolicy = Field(default_factory=lambda: TreasuryPolicy(id="default"))
    max_steps: int = Field(20, ge=1, le=24)
    timeout_seconds: int = Field(180, ge=5, le=300)
    max_cost_usd: Decimal = Field(Decimal("0.75"), gt=0, le=5)

    @model_validator(mode="after")
    def _one_target(self) -> "Investigation":
        if (
            sum(v is not None for v in (self.case_id, self.treasury, self.proposal, self.payment))
            != 1
        ):
            raise ValueError(
                "Specify one case, treasury, governance proposal or hypothetical payment"
            )
        return self


class Observation(Frozen):
    id: str
    kind: str
    text: str
    evidence_ids: tuple[str, ...] = ()
    asset: str | None = None
    value: Decimal | None = None


class Decision(Frozen):
    action: str
    intent: Literal["discover", "cross_check", "plan", "recover", "escalate", "conclude"]
    references: tuple[str, ...]


NVIDIA_PLANNER = "nvidia/nemotron-3.5-lightning-30b-a3b"
NVIDIA_VERIFIER = "nvidia/nemotron-3-ultra-550b-a55b"


class Call(Frozen):
    model: str
    response_id: str
    latency_ms: int
    usage: Usage
    cost_usd: Decimal | None

    @model_validator(mode="after")
    def _price_source(self) -> "Call":
        if (self.model in (NVIDIA_PLANNER, NVIDIA_VERIFIER)) != (self.cost_usd is None):
            raise ValueError("Only the NVIDIA models use unpriced request accounting")
        return self


ClaimSection = Literal["verdict", "finding", "outcome", "blocker"]
Verdict = Literal["ready_at_cutoff", "verified_simulation", "blocked", "investigated"]


class Claim(Frozen):
    id: str
    section: ClaimSection
    text: str
    evidence_ids: tuple[str, ...]


class InvestigationReport(Frozen):
    scope: Literal["pinned_cutoff", "hypothetical_payment", "live_investigation"]
    verdict: Verdict
    claims: tuple[Claim, ...]
    next_actions: tuple[str, ...]


class Exhibit(Frozen):
    id: str
    source_ids: tuple[str, ...]
    content: str


class Rejection(Frozen):
    claim_id: str
    reason: str
    correction: str
    rejected_claim: Claim | None = None


class Review(Frozen):
    candidate: InvestigationReport | None = None
    round: int = Field(ge=0, le=2)
    rejected: tuple[Rejection, ...]
    model_rejected: tuple[str, ...] = ()
    call: Call | None = None


Phase = Literal[
    "planning", "selected", "observed", "blocked", "finished", "verifying", "reviewed", "revising"
]


class Event(Frozen):
    run_id: str
    evidence: tuple[Evidence, ...] = ()
    seq: int
    elapsed_ms: int
    phase: Phase
    review: Review | None = None
    action: str | None = None
    decision: Decision | None = None
    call: Call | None = None
    observations: tuple[Observation, ...] = ()
    detail: str | None = None


class InvestigationResult(Frozen):
    run_id: str
    verification_status: Literal["unverified", "verified", "escalated"] = "unverified"
    reviews: tuple[Review, ...] = ()
    verification_evidence: tuple[Exhibit, ...] = ()
    report: InvestigationReport | None = None
    status: Verdict
    blockers: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    trace: tuple[Event, ...]
    latency_ms: int
    provider: Literal["openai", "nvidia"] = "openai"
    nvidia_requests: int = Field(default=0, ge=0)
    openai_cost_usd: Decimal
    outstanding_reservation_usd: Decimal
    request: Investigation | None = None
    attempts: tuple[FundingPlan, ...] = ()
    captured_quotes: tuple[QuoteRead, ...] = ()
    plan: FundingPlan | None = None
    funding_inputs: FundingInputs | None = None
    prepared: Prepared | None = None
    simulation: SimulationReport | None = None

    @model_validator(mode="after")
    def _verified_report(self) -> "InvestigationResult":
        if self.provider == "openai" and (
            self.nvidia_requests or any(e.call and e.call.cost_usd is None for e in self.trace)
        ):
            raise ValueError("OpenAI investigations cannot contain NVIDIA requests")
        if self.provider == "nvidia":
            if any(r.call and r.call.model != NVIDIA_VERIFIER for r in self.reviews):
                raise ValueError("Unexpected NVIDIA verifier")
            if self.openai_cost_usd or self.outstanding_reservation_usd:
                raise ValueError("NVIDIA investigations cannot claim OpenAI charges")
            if self.nvidia_requests < sum(e.call is not None for e in self.trace):
                raise ValueError("Missing NVIDIA attempts")
            if any(
                e.call
                and e.call.model != (NVIDIA_VERIFIER if e.phase == "reviewed" else NVIDIA_PLANNER)
                for e in self.trace
            ):
                raise ValueError("Unexpected NVIDIA role")
        if self.verification_status != "verified":
            if self.report is not None:
                raise ValueError("Unverified results cannot publish a verified report")
            return self
        if not self.report or self.report.verdict != self.status or not self.reviews:
            raise ValueError("Verified outcome requires a matching reviewed report")
        final = self.reviews[-1]
        if (
            final.rejected
            or not final.call
            or not (
                final.call.model == NVIDIA_VERIFIER
                if self.provider == "nvidia"
                else final.call.model == "gpt-6.2-astra"
                or final.call.model.startswith("gpt-6.2-astra-")
            )
        ):
            raise ValueError("Final independent verifier review must accept all claims")
        if final.candidate and self.report != final.candidate:
            raise ValueError("Final report differs from the accepted candidate")
        if tuple(r.round for r in self.reviews) != tuple(range(len(self.reviews))):
            raise ValueError("Invalid verification round sequence")
        exhibits = {e.id for e in self.verification_evidence}
        if any(
            not c.evidence_ids or not set(c.evidence_ids) <= exhibits for c in self.report.claims
        ):
            raise ValueError("Published claims must cite audited exhibits")
        return self

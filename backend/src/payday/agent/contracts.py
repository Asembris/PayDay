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


class Call(Frozen):
    model: str
    response_id: str
    latency_ms: int
    usage: Usage
    cost_usd: Decimal


class Event(Frozen):
    run_id: str
    evidence: tuple[Evidence, ...] = ()
    seq: int
    elapsed_ms: int
    phase: Literal["planning", "selected", "observed", "blocked", "finished"]
    action: str | None = None
    decision: Decision | None = None
    call: Call | None = None
    observations: tuple[Observation, ...] = ()
    detail: str | None = None


class InvestigationResult(Frozen):
    run_id: str
    status: Literal["verified_simulation", "ready_at_cutoff", "investigated", "blocked"]
    blockers: tuple[str, ...]
    evidence: tuple[Evidence, ...]
    trace: tuple[Event, ...]
    latency_ms: int
    openai_cost_usd: Decimal
    outstanding_reservation_usd: Decimal
    request: Investigation | None = None
    attempts: tuple[FundingPlan, ...] = ()
    captured_quotes: tuple[QuoteRead, ...] = ()
    plan: FundingPlan | None = None
    funding_inputs: FundingInputs | None = None
    prepared: Prepared | None = None
    simulation: SimulationReport | None = None

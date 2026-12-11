# Architecture

## Goals

1. Ground every statement in verifiable evidence (on-chain first, then governance text, then APIs).
2. Separate *facts* (deterministic, reproducible) from *judgement* (LLM explanation, flagged as such).
3. Stay read-only end to end.

## Components

```
            ┌──────────── frontend (React/TS) ────────────┐
            │  renders cases, readiness, evidence trails  │
            └───────────────┬─────────────────────────────┘
                            │ /api (same origin, no keys)
┌───────────────────────────▼──────────────────────────────────────┐
│ backend (FastAPI, GET-only)                                       │
│                                                                   │
│  contracts/  Pydantic models: Obligation, TreasurySnapshot,       │
│              PriceObservation, LiquidityQuote, TreasuryPolicy,    │
│              FundingPlan, Evidence, DemoCase                       │
│  money.py    Decimal-only arithmetic, base-unit conversion        │
│  agent/      LangGraph StateGraph                                 │
│              M1: select_open_obligations → audit_evidence         │
│              M2+: holdings → prices → liquidity → plan → verify   │
│  integrations/                                                    │
│     http.py            httpx + OS trust store                     │
│     spl_governance.py  ProposalV2 decoder (Jito governance)       │
└──────┬───────────────┬───────────────┬───────────────┬────────────┘
       │ Helius RPC    │ CoinGecko Pro │ Jupiter lite  │ OpenAI
       │ DAS, Enhanced │ spot, onchain,│ quote, price  │ Responses API,
       │ Tx (read)     │ history, range│ v3 (read)     │ structured output
```

## Data flow (target, M2–M4)

1. **Obligations** come from governance: on-chain proposals (decoded, authoritative for status and
   executed payloads) reconciled against forum text (authoritative for intent only).
2. **Holdings** are a slot-pinned snapshot of the treasury owner's native SOL and SPL/Token-2022
   balances. Unverified mints are excluded and the exclusion is recorded.
3. **Prices** come from CoinGecko (aggregate and on-chain pool prices) with Jupiter price v3 as a
   cross-check; divergence beyond policy marks the plan `undetermined`.
4. **Liquidity** comes from Jupiter quotes sized to the actual shortfall; `priceImpactPct` is a
   fraction (verified: 100k JTO quote returned 0.0294 against a ~2.9% gap to the reference price).
5. **Planning** is deterministic: cover from the settlement asset first, then the cheapest
   policy-compliant swaps. The LLM never computes amounts.
6. **Verification**: a second model (`OPENAI_VERIFIER_MODEL`) checks that each narrative claim maps
   to an evidence id; unmapped claims are dropped.

## Key decisions

| Decision | Rationale |
| --- | --- |
| On-chain decode over Realms UI | Realms is a SPA; decoding `ProposalV2` gives state, votes and payload with no third party. |
| `Decimal` + raw integers | Exact, reproducible arithmetic; floats rejected at the boundary. |
| Frozen Pydantic models | Contracts are values; a plan cannot be mutated after policy checks. |
| GET-only API | No endpoint can trigger a side effect; enforced by a test. |
| Status from chain, not text | JIP-20's text says SOL and JitoSOL; the executed payload was SOL. |
| No premature abstractions | One HTTP factory, no provider interfaces until a second implementation exists. |

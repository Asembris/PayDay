# Architecture

## Goals

1. Ground every statement in verifiable evidence (on-chain first, then governance text, then APIs).
2. Separate *facts* (deterministic engine output) from *judgement* (agent reasoning, flagged as such).
3. Act as an adaptive agent: investigate, select tools, plan, verify and revise within bounds.
4. Never custody signing keys, sign or broadcast. Unsigned transaction construction and simulation are allowed (M4).

## Components

```
            ┌──────────── frontend (React/TS) ────────────┐
            │  renders cases, readiness, evidence trails  │
            └───────────────┬─────────────────────────────┘
                            │ /api (same origin, no keys)
┌───────────────────────────▼──────────────────────────────────────┐
│ backend (FastAPI)                                                 │
│                                                                   │
│  contracts/  Pydantic models: Obligation, TreasurySnapshot,       │
│              PriceObservation, LiquidityQuote, TreasuryPolicy,    │
│              FundingPlan, Evidence, DemoCase                       │
│  money.py    Decimal-only arithmetic, base-unit conversion        │
│  agent/      LangGraph StateGraph                                 │
│              M1: select_open_obligations → audit_evidence         │
│              M5: adaptive tool selection and simulation loop      │
│  integrations/                                                    │
│     http.py            httpx + OS trust store                     │
│     spl_governance.py  ProposalV2 decoder (Jito governance)       │
└──────┬───────────────┬───────────────┬───────────────┬────────────┘
       │ Helius RPC    │ CoinGecko Pro │ Jupiter lite  │ OpenAI or NVIDIA
       │ DAS, Enhanced │ spot, onchain,│ quote, price  │ Responses or Chat Completions,
       │ Tx (read)     │ history, range│ v3 (read)     │ structured output
```

## Agent loop (M5–M6)

```
             ┌──────────────────────────────────────────────┐
             ▼                                              │ revise (bounded:
  investigate ──► select tools ──► call tools ──► plan ──► verify ─┤ max iterations,
   (what is      (governance,     (observations   (engine     (verifier model │ tool budget)
    unknown?)     holdings,        stored as       output,     + recompute)    │
                  prices,          Evidence)       unsigned                    ▼
                  liquidity,                       drafts,             report or `undetermined`
                  engine,                          simulation)         with reasons
                  simulation)
```

- The **planner** decides which tool to call next from what is still unknown or contradictory.
- **Tools** are deterministic and typed: governance decoder, holdings, prices, Jupiter quotes,
  the funding engine (M3), unsigned-transaction builder and simulator (M4).
- The M6 **verifier** sends source exhibits and the candidate report to a separate reviewer (Astra by default or [Nemotron Ultra](nvidia.md)). It also reruns the funding calculation and reconciles bank receipts. Rejections return to the planner for at most two revisions. [Verification contract and results](verification.md)
- **Bounds**: fixed iteration and tool-call budgets; exhaustion yields `undetermined`, never a guess.
- The M5 planner chooses an action and cites observations. Financial results come from the tools. See the [investigation trace and API](adaptive-agent.md).

## Data sources

1. **Obligations**: on-chain proposals and their payload accounts (authoritative for status and
   payload), reconciled with forum text (intent only).
2. **Holdings**: slot-pinned owner snapshots with a completeness label (`complete`, `filtered`,
   `partial`).
3. **Prices**: CoinGecko (aggregate and on-chain) cross-checked with Jupiter price v3.
4. **Liquidity**: Jupiter quotes sized to shortfalls. Coverage uses the quoted minimum output
   (`otherAmountThreshold`), not the expected output. `priceImpactPct` is a fraction.
5. **Simulation** (M4): `simulateTransaction` with `sigVerify: false` on unsigned drafts.

## Replay integrity

Historical cases split **inputs** (only facts observable at `as_of`) from **ground truth** (what
happened afterwards). Contract validators reject input evidence observed after `as_of` and
executed obligations in inputs. Ground truth is for evaluation only and never enters the agent's
state.

## Safety boundary

| Allowed | Prohibited |
| --- | --- |
| Reading chain, APIs and governance | Holding or requesting private keys or seed phrases |
| Building unsigned transactions (M4) | Signing any transaction or message |
| `simulateTransaction` with `sigVerify: false` | `sendTransaction`, `sendRawTransaction`, bundle submission |
| Advisory funding plans (`executable: false`) | Any endpoint that mutates on-chain state |

## Key decisions

| Decision | Rationale |
| --- | --- |
| On-chain decode over Realms UI | Realms is a SPA; decoding `ProposalV2` gives state, votes and payload with no third party. |
| `Decimal` + raw integers | Exact, reproducible arithmetic; floats rejected at the boundary. |
| Frozen Pydantic models | Contracts are values; a plan cannot be mutated after policy checks. |
| Explicit investigation POST | Only the investigation routes accept POST. They can incur metered model charges and simulate unsigned drafts. |
| No signing or broadcast | Enforced by contracts (`signed`/`broadcast` are `Literal[False]`) and a static guard test. |
| Status from chain, not text | JIP-20's text says SOL and JitoSOL; the executed payload was SOL. |
| Explicit provider | OpenAI Responses or NVIDIA Chat Completions with distinct planner and reviewer requests, separate allowances and no automatic fallback. |

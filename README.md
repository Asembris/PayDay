<div align="center">

<img src="docs/assets/readme/hero.svg" width="100%" alt="Payday: an engraved payment-readiness certificate. A guilloché seal turns while five stations, Read, Price, Route, Simulate and Verify, light in order, and a stamp strikes: verified in simulation, unsigned, not broadcast.">

<br/>

[![Live demo: pending](https://img.shields.io/badge/live_demo-pending_deployment-a8863a?style=for-the-badge)](#try-it)
[![Demo video: pending](https://img.shields.io/badge/3--minute_video-pending-a8863a?style=for-the-badge)](#try-it)
[![Judge walkthrough](https://img.shields.io/badge/judge_walkthrough-5_minutes-2e6b5b?style=for-the-badge)](#judge-walkthrough)

[![CI](https://github.com/Asembris/PayDay/actions/workflows/ci.yml/badge.svg)](https://github.com/Asembris/PayDay/actions/workflows/ci.yml)
[![Offline assurance](https://img.shields.io/badge/offline_assurance-10%2F10_reproduced-2e6b5b)](docs/ci.md#payday-offline-assurance)
[![Planted lies](https://img.shields.io/badge/planted_lies-6%2F6_rejected-2e6b5b)](docs/verification.md#verification-errors-and-revisions)
[![Signing paths](https://img.shields.io/badge/signing_or_broadcast_paths-none-a83a2c)](backend/tests/test_no_signing.py)

[![Solana](https://img.shields.io/badge/Solana-mainnet-14232b?logo=solana&logoColor=white)](https://solana.com/docs/rpc/http/simulatetransaction)
[![CoinGecko API](https://img.shields.io/badge/CoinGecko_API-market_data-8dc647)](https://www.coingecko.com/en/api/)
[![Jupiter](https://img.shields.io/badge/Jupiter-swap_v1-2a6a86)](https://dev.jup.ag/docs/api-reference/swap/swap-instructions)
[![LangGraph](https://img.shields.io/badge/LangGraph-agent-1a2a33?logo=langchain)](https://langchain-ai.github.io/langgraph/)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3c4c54?logo=python&logoColor=white)](backend/pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-backend-2e6b5b?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/React_19-TypeScript-2a6a86?logo=react&logoColor=white)](frontend/package.json)
[![Docker](https://img.shields.io/badge/Docker-zero--key-3c4c54?logo=docker&logoColor=white)](compose.yaml)

</div>

## Before a treasury pays, Payday proves it can

DAOs vote on payments in one language and settle them in another. A proposal says "$3.5M in JitoSOL" or "reimburse 2,828 JitoSOL"; the treasury holds something else, the price moves, the swap has a floor, the recipient needs a token account, and rent comes out of the fee payer. Most of this is discovered at execution time, by a multisig signer with a wallet open.

**Payday is an autonomous agent that answers one question before anyone signs:** can this treasury pay what it owes, in the asset it owes, within its own policy, and what is still unknown?

Payday proves payment readiness under the conditions it observes. Prices, routes and balances can change before execution, so readiness carries no execution guarantee.

It reads governance and balances on Solana, prices them with CoinGecko, finds executable Jupiter routes, builds the unsigned payment, simulates it against mainnet state, and has a second model check every claim against the evidence. It never holds a key, never signs, never broadcasts.

**Built for** DAO delegates deciding how to vote, treasury stewards planning conversions, and multisig signers checking a payment before they approve it.

### What it has measured

| | Result | Label |
| --- | --- | --- |
| **Atomic settlement** | Two swaps and two payments in one v0 message at slot 480,294,699. 312.593594396 JTO and 0.658705394 JitoSOL became 98.513969 USDC (floor 98.017307); recipients gained exactly 60 and 40 USDC. | Hypothetical · Simulated |
| **Autonomous recovery** | A 100 USDC objective: the planner's first route was rejected by the draft builder, so it retired it, read new markets, funded through JitoSOL and verified the payment in simulation. 14 decisions, 32.9 s, $0.0416. | Hypothetical · Recorded |
| **Knowing when to stop** | The same objective under a tighter fee allowance: swap simulated fine, but 759,475 lamports of fee and rent exceeded the 200,000 allowance. Verdict withheld with `fee_budget`. | Hypothetical · Simulated |
| **Planted lies** | Six reports, each with one falsified claim, all rejected. The honest control was released. | Recorded |
| **Frozen 40-report panel** | Deterministic plus model review: 10/10 valid released, 30/30 mutated rejected. Astra alone caught 19/30, which is why both ship. | Recorded |
| **Real governance** | Historical replays covered JIP-5, JIP-8 and JIP-20. The agent found that JIP-20's forum mentions JitoSOL while its payload pays native SOL. A separate investigation recorded on December 11, 2026 found 693,249.05 JTO in JIP-41's vault against roughly 742,000 mentioned in the forum. | Historical · Recorded |

Every figure links to a committed artifact in the [evidence ledger](docs/claims.md), and the [offline assurance runner](docs/ci.md#payday-offline-assurance) recomputes the financial and verification claims with the network blocked. The five labels mean different things and Payday never blurs them:

> **Hypothetical** objectives were invented for the demo · **Recorded** runs were captured on mainnet on December 11, 2026 and replay exactly · **Historical** cases see only what was knowable at their cutoff · **Live** reads are fresh and can change · **Simulated** messages ran through `simulateTransaction` unsigned; nothing was executed and no governance approved them.

<table>
<tr>
<td width="50%"><img src="docs/assets/readme/overview.png" alt="Payday overview: the headline 'Before a treasury pays, Payday proves it can', an engraved seal showing $7.82M of indicative value, and the Jito DAO treasury ledger priced with CoinGecko aggregate prices."></td>
<td width="50%"><img src="docs/assets/readme/investigation.png" alt="Investigation replay of the 100 USDC adaptive recovery: a lane graph of tool calls across chain, CoinGecko markets, Jupiter liquidity, funding engine, bank simulation and review, with one rejected simulation and an outcome card reading Verified in simulation."></td>
</tr>
<tr>
<td><sub><b>Overview.</b> The Jito treasury, valued exactly with CoinGecko prices. Each band of the seal is one holding.</sub></td>
<td><sub><b>Investigation replay.</b> Every tool call, the rejected route (red) and the final verdict, replayed at recorded pace.</sub></td>
</tr>
<tr>
<td><img src="docs/assets/readme/settlement.png" alt="Settlement view: two payments, two swaps, one atomic message. USDC, JTO and JitoSOL flow into one message that pays 60 and 40 USDC, with the simulation receipt: ready with a swap, bank slot 480,294,699, 302,857 compute units, signed no, broadcast no."></td>
<td><img src="docs/assets/readme/verification.png" alt="Verification view: six planted lies and one honest report. The fabricated-amount draft is struck through and rejected as the wrong quantity."></td>
</tr>
<tr>
<td><sub><b>Atomic settlement.</b> Funding and payment either settle together or not at all. Signed: no. Broadcast: no.</sub></td>
<td><sub><b>Verification.</b> A fabricated amount, struck and sent back with the correction.</sub></td>
</tr>
</table>

## Try it

| | |
| --- | --- |
| **Live deployment** | _Placeholder: URL added when the M8 deployment is published._ |
| **Three-minute demo video** | _Placeholder: link added when the video is recorded._ |
| **Run it yourself, no keys** | `docker compose up --build -d`, then open http://127.0.0.1:8000 |

### Judge walkthrough

About five minutes, entirely on recorded evidence. No account or key needed.

1. **Overview.** The Jito treasury ledger, priced with CoinGecko and stamped **Recorded**. Open *How to read the provenance stamps*.
2. **Investigations → "100 USDC: first adaptive recovery".** Press *Replay*. Watch a route get rejected at 16 s and the planner switch funding source. The certificate on the right fills as the run completes.
3. **Funding.** Move a policy dial, such as the share of CoinGecko 24h volume or pool reserves a sale may use. The plan is recomputed server-side from the same recorded observations, and the chosen route can change.
4. **Settlement.** Two swaps, two payments, one message. Open *Program logs* to see the compute budget per instruction.
5. **Verification.** Click through the six planted lies. Then *Caught, corrected, then released* shows the agent repairing its own report.
6. **Markets.** What CoinGecko contributes to every decision, per asset.
7. **Reproduce the numbers** (needs [uv](https://docs.astral.sh/uv/)): `cd backend && uv sync && uv run python scripts/offline_assurance.py` prints 10/10 checks with outbound network blocked.

On a deployment with judge access enabled, **Investigations → Open the live investigation desk** runs a fresh investigation for up to 180 seconds, capped at $0.50 for OpenAI or a separate request allowance for NVIDIA ([how access works](docs/backend-hardening.md#judge-access-in-the-product-ui)).

## How it works

```mermaid
flowchart TD
    UI["React UI · same origin, no keys"] -->|"/api"| API["FastAPI"]
    API --> REC[("Recorded evidence · public")]
    API --> AGENT["LangGraph agent"]
    subgraph Agent["Bounded agent"]
        AGENT --> LLM["OpenAI: Sol plans, Astra reviews"]
        AGENT --> LEDGER[("SQLite spend ledger")]
        AGENT --> TOOLS["Typed deterministic tools"]
    end
    subgraph Tools["What the tools compute"]
        TOOLS --> ENGINE["Funding engine · Decimal only"]
        TOOLS --> BUILD["Unsigned v0 message builder"]
    end
    subgraph Providers["Read-only providers"]
        CG["CoinGecko API"]
        RPC["Helius RPC · Solana mainnet"]
        JUP["Jupiter"]
    end
    TOOLS -->|"prices, volume, TWAP, pools"| CG
    TOOLS -->|"balances, governance, history"| RPC
    BUILD -->|"quotes, swap instructions"| JUP
    BUILD -->|"simulateTransaction, sigVerify false"| RPC
```

The diagrams show the default OpenAI configuration. The [experimental NVIDIA provider](docs/nvidia.md) pairs Nemotron Lightning with a separate Ultra reviewer.

The models choose **what to look at next**. They never supply an amount, an address, an instruction or a verdict. Those come from typed, deterministic tools, and the final classification is computed from tool results ([adaptive agent](docs/adaptive-agent.md)).

### The autonomous loop

```mermaid
flowchart TD
    START(["Objective: treasury, proposal or hypothetical payment"]) --> PLAN
    PLAN["Sol picks one tool<br/>citing prior observations"] --> CALL["Run the tool"]
    CALL --> OBS["Store the observation as evidence"]
    OBS --> BOUND{"Step, time or<br/>spend limit reached?"}
    BOUND -->|yes| STOP(["Undetermined, with reasons"])
    BOUND -->|no| DONE{"Enough evidence<br/>for a verdict?"}
    DONE -->|no| PLAN
    DONE -->|yes| REPORT["Build report from tool results"]
    REPORT --> VERIFY["Independent verification"]
    VERIFY -->|released| OUT(["Verified report"])
    VERIFY -->|claim rejected| PLAN
```

Defaults allow 20 decisions, 180 seconds and $0.75 per run. Hard caps are 24 decisions, 300 seconds and 96 provider exchanges, under a cumulative ceiling enforced atomically in SQLite. A rejected tool result stays in the trace; the planner has to route around it.

### Verification and revision

```mermaid
sequenceDiagram
    participant S as Sol (planner)
    participant D as Deterministic rechecks
    participant A as Astra (reviewer)
    S->>D: Candidate report + evidence IDs
    D->>D: Rerun funding, rebuild message, reconcile receipts
    S->>A: Claims + exhibits only (no planner dialogue)
    A-->>S: Decision on every claim
    alt any claim rejected
        S->>S: Investigate, rebuild from source records, or escalate
        S->>D: Revised report (at most 2 rounds)
    else all claims pass both checks
        D-->>S: Release report
    end
    Note over S,A: Corrupt receipt, expired budget or final rejection withholds the report
```

Both checks must pass. A malformed model decision cannot approve anything ([verification](docs/verification.md)).

### Financial safeguards

```mermaid
flowchart TD
    Q["Swap candidate"] --> P1{"CoinGecko aggregate, on-chain and TWAP<br/>agree with Jupiter within 10%?"}
    P1 -->|yes| P2{"Inside CoinGecko volume<br/>and pool-reserve shares?"}
    P2 -->|yes| P3{"Quote fresh, impact and<br/>slippage inside policy?"}
    P3 -->|yes| P4{"Guaranteed minimum output<br/>covers the payment?"}
    P4 -->|yes| P5{"Reserves, sale caps,<br/>fee and rent budget hold?"}
    P5 -->|yes| SIM["Unsigned atomic simulation on mainnet state"]
    SIM --> P6{"Every balance reconciles<br/>to the base unit?"}
    P6 -->|yes| OK(["Verified in simulation · signed false · broadcast false"])
    P1 & P2 & P3 & P4 & P5 & P6 -->|no| X(["Refused, with the reason recorded"])
```

Coverage counts only Jupiter's guaranteed `otherAmountThreshold`, never the expected output. Arithmetic is `Decimal` and exact base units; floats are rejected at the boundary. Policies are frozen values, so a plan cannot change after it was checked.

## How CoinGecko API is used

CoinGecko is the reason Payday knows **how much it is allowed to sell**, not just what things cost.

| CoinGecko data | Decision it drives |
| --- | --- |
| `/simple/price` aggregate USD price, 24h volume, update time | Treasury valuation; observation freshness (900 s by default) |
| `/onchain/simple/networks/solana/token_price/{mint}` | A second, on-chain price for the exact mint, used to detect divergence |
| `/coins/{id}/market_chart/range` hourly history | Seven-day TWAP and volume series, bounded to the cutoff so replays cannot see the future |
| `/onchain/networks/solana/tokens/{mint}/pools` | Largest pool's USD reserves: a sale may not exceed 0.1% of it by default |

Swaps are sized at the pessimistic edge of the band formed by those prices and Jupiter's. If the sources disagree by more than 10%, the market is refused. Sale size is capped by the smaller of CoinGecko's aggregate and on-chain 24h volume. In the [recorded capture](docs/funding-engine.md), tightening only the CoinGecko volume share from 0.1% to 0.001% cut admissible JitoSOL to $24.86 and **switched the selected route to SOL**. Every call, with code links, is in [CoinGecko and Solana in detail](docs/integrations.md#coingecko-api).

Price and market data powered by [CoinGecko API](https://www.coingecko.com/en/api/). The product carries this credit beside the treasury ledger and on every page, and a test enforces it ([`App.test.tsx`](frontend/src/App.test.tsx)).

## How Solana is used

Solana is where Payday finds the obligation, the money and the proof.

- **Obligations from chain, not text.** Payday decodes SPL Governance `ProposalV2` and `ProposalTransactionV2` accounts of the Jito DAO directly, and a finalized census covered 115 proposals. JIP-20's forum mentions JitoSOL; its pre-vote payload transfers 2,827.801435757 native SOL. Payday trusts the payload.
- **Holdings at a slot.** Native SOL, SPL Token and Token-2022 balances, finalized, with history bounded by slot so a 2024 replay sees 2024 balances.
- **Unsigned v0 messages.** Jupiter swap instructions, address lookup tables, idempotent token-account creation and `TransferChecked`, compiled with the treasury as fee payer and no signature.
- **`simulateTransaction` as proof.** `sigVerify: false` and `replaceRecentBlockhash: true` against mainnet state. Payday reconciles every pre/post balance, the swap floor, the 5,000-lamport fee and the rent for new accounts. Without this, the fee-limited payment above would have looked fundable.
- **Governance instruction export.** Payday exports only fixed transfers funded directly from existing treasury balances. Swap-funded payments are unsupported. It rederives the governance and native-treasury PDAs from finalized bytes and checks the SPL Governance `InstructionData` against a candidate proposal's stored bytes.

Every RPC method and its purpose: [CoinGecko and Solana in detail](docs/integrations.md#solana).

## Quickstart

### Zero keys, one command

Requires Docker. Serves the production UI and `/api` from one origin, non-root, on a read-only filesystem, with every recorded investigation available.

```sh
docker compose up --build -d          # http://127.0.0.1:8000
curl http://127.0.0.1:8000/api/health # {"status":"ok","version":"0.1.0"}
docker compose down
```

### From source

Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 24.

```sh
# terminal 1, from the repository root
cd backend && uv sync && uv run uvicorn payday.main:app --reload   # http://127.0.0.1:8000/api/health
# terminal 2, from the repository root
cd frontend && npm ci && npm run dev                               # http://localhost:5173, proxies /api
```

### Optional live setup

Live reads and new investigations need provider keys on the server. Copy [`.env.example`](.env.example) to `.env`, which git ignores:

| Variable | Needed for |
| --- | --- |
| `COINGECKO_API_KEY` | CoinGecko Pro market reads |
| `HELIUS_API_KEY` | Solana mainnet RPC and simulation |
| `LLM_PROVIDER` | Server-side choice of `openai` (default) or `nvidia`. No automatic fallback. |
| `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_VERIFIER_MODEL` | OpenAI planner and independent reviewer |
| `NVIDIA_API_KEY`, `NVIDIA_CALL_LIMIT`, `NVIDIA_RUN_LIMIT` | NVIDIA key, cumulative development attempts (default 0) and per-run attempts (default 24). [Setup, benchmarks and limitations](docs/nvidia.md) |
| `PAYDAY_DEPLOYMENT_*`, `PAYDAY_JUDGE_INVITATION` | Authorized live runs on a deployment, under a separately provisioned lifetime allowance (up to $5 for OpenAI, request count for NVIDIA) ([setup](docs/backend-hardening.md#deployment-spending--pass-for-a-shared-durable-volume)) |

Jupiter needs no key. Keys are read only by the backend and never reach the browser. Live runs spend real money, bounded per run and by a cumulative ledger, and fresh market data can produce a different verdict from the recordings.

```sh
cd backend
uv run python -m payday.agent.demo payment     # a new, billable investigation
uv run python -m payday.simulation_demo --capture
```

### Offline assurance

```sh
cd backend
uv run python scripts/offline_assurance.py     # 10 claims recomputed, network blocked
uv run pytest -m "not live"                    # recorded responses and offline checks
uv run python scripts/summarize_panel.py       # the 40-report panel counts
uv run python scripts/multiswap_demo.py        # replay the atomic settlement receipt
```

## Quality and CI

One workflow, eleven parallel jobs, one release gate. It needs no secrets and never calls a paid API ([pipeline](docs/ci.md)).

| Area | Gate | Measured locally |
| --- | --- | --- |
| Backend | Ruff, strict mypy, offline pytest | 240 passed · 86.0% lines, 69.8% branches (reported) |
| Frontend | TypeScript, Vitest, build, bundle budget | 27 passed; 243.8 kB gzip JS |
| End to end | Playwright with axe WCAG 2.1 AA, no third-party requests | 22 passed (desktop and mobile) |
| Lighthouse | Accessibility ≥ 95, best practices and SEO ≥ 90 | Accessibility 100 on three pages |
| Assurance | Published claims recompute from committed evidence | 10/10 |
| Container | Build, 12-check smoke test, Trivy on fixable HIGH/CRITICAL | 0 fixable findings |
| Security | gitleaks over full history, pip-audit, npm audit, actionlint, zizmor, Bandit, CodeQL when eligible | No findings at gate level |

## Limitations

Payday's claims are only as wide as its evidence, so here is where they stop.

- **Scope.** Governance decoding supports the Jito DAO's SPL Governance deployment, and markets support six assets. A real Pyth reserve mandate was investigated; the agent escalated and planning stayed blocked because PYTH and its governance program are outside that scope ([details](docs/backend-hardening.md#documented-governance-obligation--partial)).
- **No real payment was made.** Every payment Payday prepared is hypothetical. Simulation shows a message's effect at one slot; it is not execution and carries no governance approval.
- **Evaluation is finite.** The 40-report panel uses canonical report wording, so it does not measure open-ended paraphrase or population error rates. The recorded OpenAI reviewer alone missed 11 of 30 mutations, and one clean report was initially rejected before a rebuild passed.
- **Historical snapshots are often partial.** Partial inventories can prove a payment is covered but cannot prove a treasury is insolvent. JIP-5 stays undetermined because its partial snapshot cannot establish the fee allowance.
- **Providers are trusted for what they return.** The verifier audits captured provider data; it cannot detect a compromised upstream.
- **Deployment model.** Live runs assume one trusted backend and a single durable SQLite volume. The container image carries Debian CVEs with no upstream fix yet; the gate fails only on fixable ones ([details](docs/ci.md#known-limitations)).

## Development since December 1

The whole repository was built in the hackathon window, milestone by milestone, each through its own pull request: foundation, evidence ingestion, funding engine, simulation, adaptive agent, verification, hardening, product experience and CI/CD ([log with links](docs/development-log.md)). M8, the evaluation report, deployment and submission, is next.

## Documentation

[Product scope](docs/product-scope.md) · [Architecture](docs/architecture.md) · [Integrations](docs/integrations.md) · [Evidence ledger](docs/claims.md) · [Demo cases](docs/demo-cases.md) · [Funding engine](docs/funding-engine.md) · [Simulation](docs/transaction-simulation.md) · [Adaptive agent](docs/adaptive-agent.md) · [Verification](docs/verification.md) · [Hardening](docs/backend-hardening.md) · [CI/CD](docs/ci.md) · [Roadmap](docs/roadmap.md)

<sub>Built for the CoinGecko × Superteam Long Tail hackathon, AI Agents track. Payday gives no investment advice and makes no price predictions.</sub>

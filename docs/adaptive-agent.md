# Adaptive investigations

Payday runs a LangGraph decision loop over the existing evidence, funding and unsigned simulation tools. Every iteration gives the planner the target, immutable policy, observations and currently admissible tool names. In the default OpenAI configuration, Sol chooses one action, an intent and up to four prior observation IDs. Astra can take one decision when a comparison or rejection warrants additional reasoning. Neither model can supply an amount, address, instruction, policy override or financial conclusion. The final classification is computed from tool results.

## Recorded investigations

These M5 OpenAI runs were recorded on December 11, 2026, before independent report review. See also the [December 13 NVIDIA replays](nvidia.md#live-investigations). The pinned case cutoffs govern their financial evidence. Elapsed times include model decisions and provider reads. Opening a record is free.

| Target and record | Outcome | Decisions | Elapsed | Model cost |
| --- | --- | ---: | ---: | ---: |
| [JIP-20](../data/investigations/jip20-787eb5c7d4d34519b8842f7f2565baf1.json) | Native SOL covered at cutoff. The forum uses both SOL and JitoSOL for the reimbursement. The inserted payload transfers 2,827.801435757 native SOL. | 7 | 25.139 s | $0.035782 |
| [JIP-41](../data/investigations/jip41-9e7021dddb0f44328096392d1109ccfd.json) | Three proposed USD budgets lack approval, recipient addresses and a settlement fixing. The forum mentions about 742,000 JTO. The external vault held 693,249.05 JTO. | 8 | 16.343 s | $0.0122593 |
| [JIP-5](../data/investigations/jip5-461b1e7b1770403caff865ab40d6c58e.json) | JTO holdings cover the transfer. The partial historical snapshot cannot establish the 100,000-lamport fee budget. | 4 | 7.015 s | $0.006158 |
| [JIP-8](../data/investigations/jip8-5cafcd757566427bb6c299706f73010c.json) | Missing approval, payee, executable historical quote and verified redemption terms. | 4 | 8.406 s | $0.006050 |
| [Hypothetical 100 USDC payment](../data/investigations/payment-5064ace610e44829a9bfdb83bfb3839b.json) | Recovered from a rejected native SOL route, funded via JitoSOL and verified the atomic payment in simulation. | 14 | 32.922 s | $0.0416485 |
| [Hypothetical payment with tighter fees](../data/investigations/rent-68bdf435359f4c7bb38fe57408564bed.json) | Diagnosed the fee and recipient account creation cost and escalated at 759,475 lamports against a 200,000-lamport portfolio limit. | 18 | 39.656 s | $0.057186 |
| [Repeat of the tighter-fee objective](../data/investigations/rent-ae0fc884a77a4ccc82c92053fd78fc7a.json) | Stopped earlier in funding. A quote's block observation postdated its response and the remaining evidence could not support the plan. | 15 | 31.000 s | $0.0456765 |

The JIP-20 planner requested governance, forum text and the inserted payload, then chose to compare the terms. The comparison tool matched rounded payment amounts and retained both source references. For JIP-41 the planner searched the captured proposal index, inspected the numbered forum revision and external vault, and selected the return-of-funds passage for comparison. The index search found zero JIP-41 name matches among 115 entries. It cannot rule out a differently named proposal. Forum keyword searches can also miss nonstandard descriptions of a pricing rule.

The successful hypothetical run started with 4 USDC. After a native SOL quote passed funding, the draft builder rejected the swap because it requires classic SPL input and output. The agent retired that route, read JTO and JitoSOL markets, captured a JitoSOL quote and invoked funding again with the original policy. At slot **480252120**, simulation debited **1.327418303 JitoSOL**, received **98.247004 USDC** against a **97.776665 USDC** minimum, credited **100 USDC** to the recipient and left **2.247004 USDC** in the treasury account. The fee was **5,000 lamports** and account creation cost **754,475 lamports**. The record contains four funding attempts, both quote captures, unsigned drafts and RPC receipts. Governance authorization and execution are both false.

## API and reproduction

Authenticated live POSTs require a provisioned deployment ledger. Free recordings and deployment configuration are documented in the [M6.5 runbook](backend-hardening.md).

POST one target to `/api/investigations` to receive an `InvestigationResult`. POST the same request to `/api/investigations/stream` to receive newline-delimited JSON. Each progress event carries a run ID, sequence number, elapsed milliseconds and phase. Tool results carry observations and evidence IDs. Planner selections carry model, response ID, token categories, latency and cost. With [NVIDIA](nvidia.md), Lightning plans and Ultra only reviews. The result reports request count and per-call USD cost is null. The final line contains the terminal result, blockers, trace and available financial artifacts. The OpenAPI document is served at `/openapi.json`.

```json
{
  "case_id": "jip20-tiprouter-reimbursement-2025",
  "policy": {"id": "review"},
  "max_steps": 16,
  "timeout_seconds": 90,
  "max_cost_usd": "0.30"
}
```

Other targets are `treasury` (inventory of a mainnet address), `proposal` (a Jito ProposalV2 address), or `payment` with `treasury`, `payee`, `symbol`, a positive decimal-string `amount` and a timezone-aware `deadline`. A user-supplied payment is always hypothetical. A live proposal can supply a payment objective only for a single outstanding native transfer in a succeeded single-option proposal. Live reads inherit the six-asset M2 allow-list and the M4 construction limits. The investigation endpoints are intended for a trusted backend deployment.

From `backend/`, run `uv run pytest -m "not live"` for offline regression checks, including the published records. Run `uv run python -m payday.agent.demo payment` for a new billable investigation and a JSON report in `.payday/investigations/`. Other demo targets are `jip5`, `jip8`, `jip20`, `jip41` and `rent`. Each run makes fresh planner choices. Live slots, prices, quote admission and simulated outcomes can change.

## Budget and evidence boundaries

During M5 both OpenAI model IDs passed the account's model lookup and returned strict JSON-schema decisions on the standard Responses endpoint. The budget ledger uses the following short-context USD rates per million tokens. [Sol model](https://developers.openai.com/api/docs/models/gpt-6.2-sol) · [Astra model](https://developers.openai.com/api/docs/models/gpt-6.2-astra) · [Pricing](https://developers.openai.com/api/docs/pricing) · [Cache charges](https://developers.openai.com/api/docs/guides/prompt-caching)

| Model | Input | Cache read | 30-minute write | 12-hour write | Output |
| --- | ---: | ---: | ---: | ---: | ---: |
| GPT-6.2 Sol | $2 | $0.10 | $2.50 | $5 | $10 |
| GPT-6.2 Astra | $8 | $0.40 | $10 | $20 | $40 |

Across development, acceptance and the live test, **192 Responses calls** used **224,903 input tokens** and **5,751 output tokens**. Sol accounted for 179 calls and $0.4767029. Astra accounted for 13 calls and $0.1586664. Total cost from provider-reported usage was **$0.6353693**, with **$0** outstanding reservations. This is usage-based accounting at the verified rates. The manifest includes calls from development runs that exhausted their bounds or stopped before reconciling all the sources. [Per-call expenditure](../data/investigations/expenditure.json)

Each OpenAI call reserves a conservative upper bound for text input at the highest applicable cache-write rate and all 512 permitted output tokens. The database enforces the run limit and the cumulative ceiling ($5 during M5) atomically. On an ambiguous response the reservation stays charged against the available budget. Model, tier, pricing envelope and cache classifications are validated before settlement. The default run permits 20 planner decisions, 180 seconds and $0.75. Hard maxima are 24 decisions, 300 seconds and 96 provider exchanges including retries. The worker can be terminated at the wall-clock deadline. A malformed decision can be retried once within those bounds.

OpenAI development commands use the persistent ledger at `.payday/m5-usage.sqlite3` or the `PAYDAY_M5_LEDGER` override. NVIDIA development uses [separate request limits](nvidia.md) and no USD estimate. The HTTP service uses its separately authorized deployment ledger. [Deployment budgets](backend-hardening.md)

Pinned investigations expose cutoff-safe case inputs, primary revision extracts, archived transfer payloads and slot-bounded account observations. The source packets can be recaptured with `uv run python -m payday.agent.sources` into a fresh directory under `.payday/captures/` using live provider reads. Evaluation outcomes, authored case notes and live market or simulation actions are excluded from the replay planner. Evidence supports readiness at the recorded cutoff. Future authority, route availability and actual payment still require new evidence.

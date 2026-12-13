# Roadmap and acceptance criteria

Eight milestones. Each lands on its own branch and merges only after review. Payday is an
**adaptive agent**: it investigates, chooses tools, plans, verifies and revises within bounds.
LLM narration is one output of that loop, not the product.

Safety boundary for every milestone: Payday may **construct unsigned transactions** and run
**safe simulation** (M4). It never holds signing keys, never signs and never broadcasts.

## M1 — Foundation & factual grounding

- [x] Git initialised; `.gitignore` committed first; `main` pushed.
- [x] Monorepo: FastAPI/Python backend (uv), React/TS frontend (Vite), LangGraph foundation, tests.
- [x] Live verification of OpenAI (both models, structured output), CoinGecko Pro, Helius
      (RPC, DAS, Enhanced Transactions) and Jupiter (quote, price v3).
- [x] JIP-5, JIP-20, JIP-41 governance and execution status from chain.
- [x] Demo cases with primary-source evidence, replay inputs separated from ground truth.
- [x] Typed contracts: obligations, holdings, market data, policies, funding plans, provenance,
      unsigned transaction drafts.
- [x] `.env.example`, locked dependencies, foundational tests, offline CI.

**Acceptance:** backend pytest, ruff, mypy `--strict`, frontend tests, `tsc` and build pass
locally and in CI without credentials; live tests pass with `PAYDAY_LIVE_TESTS=1`; secret guard
passes; no replay input is observed after its case's `as_of`.

## M2 — Evidence ingestion and a real funding-planning case

Implemented on `feat/m2-evidence-ingestion`. The JIP-8 replay rebuilds the proposed rent obligation and two account balances at slot 304,829,931, with its eventual settlement held out for evaluation. [Evidence API](api-capabilities.md) · [Demo and reproduction](demo-cases.md)

- Holdings by owner and slot (SOL, SPL, Token-2022), mint allow-list, exclusion log, completeness label.
- Prices (CoinGecko spot, on-chain, historical, range/TWAP) with Jupiter cross-check.
- Governance ingestion: proposals, payload accounts and executed transfers, time-sliced by slot so
  replays only see what existed at `as_of`.
- **Add at least one real obligation whose settlement asset is not already held in sufficient
  quantity**, so funding requires swaps, aggregation or reserve trade-offs (see
  `docs/demo-cases.md`). M1's cases are all trivially or directly coverable.

**Acceptance:** replay inputs rebuild from APIs at their slot and match committed evidence;
recorded-response tests run offline; the new case needs a nontrivial plan.

## M3 — Deterministic funding engine (agent tools)

- Pure functions over the contracts: aggregate obligations by asset and due date, apply reserves,
  size swaps, evaluate policy, emit `FundingPlan`s.
- Coverage counts only **guaranteed** swap output (`min_output`), never expected output.
- Quotes older than `max_quote_age_seconds` make a plan `undetermined`.
- Property tests: conservation, monotonicity in holdings, determinism, no float paths.

**Acceptance:** identical inputs produce byte-identical plans; replays produce verdicts consistent
with ground truth; JIP-41 yields per-obligation blockers.

## M4 — Unsigned transaction construction and safe simulation

- Build **unsigned** transactions for each funding leg and payment (Jupiter swap instructions,
  SPL/System transfers) from the plan, with the payer set to the treasury.
- Simulate with `simulateTransaction` (`sigVerify: false`, `replaceRecentBlockhash: true`) to check
  balances, compute and errors. Simulation results become evidence.
- Hard prohibitions, enforced by tests and contracts: no key material, no signing, no
  `sendTransaction` / `sendRawTransaction`, no Jito bundle submission.

**Acceptance:** every leg of a ready plan has an unsigned draft that simulates successfully or a
recorded reason it cannot; static guard finds no signing or broadcast path.

## M5 — Adaptive LangGraph agent: investigation, tool selection, planning

- Planner node chooses which tools to call (governance, holdings, prices, liquidity, engine,
  simulation) based on what is unknown, instead of a fixed pipeline.
- Investigation of discrepancies (text vs payload, claimed vs on-chain balances, price divergence).
- Tool calls are budgeted; every observation is stored as `Evidence`.

**Acceptance:** on each case the agent reaches a verdict through a recorded tool trace, and
surfaces the known discrepancies (JIP-20 SOL/JitoSOL, JIP-41 742k vs 693k JTO) unprompted.

## M6 — Verification and bounded revision

- Independent verifier model checks every claim against evidence ids and recomputes numbers via
  engine tools; failures route back to the planner.
- Revision is bounded (max iterations and tool budget); unresolved items end as `undetermined`
  with the reason, never as invented answers.

**Acceptance:** zero unverifiable claims on all cases; adversarial fixtures (contradictory
sources, stale quotes, missing payees) are caught; loops terminate within bounds.

## M7 — Product experience

- Case and proposal views, readiness timeline, evidence drawer, agent trace, policy editor,
  unsigned-transaction and simulation viewer.

**Acceptance:** a judge reproduces every number from the UI's evidence links.

## M8 — Evaluation, hardening and submission

The [evaluation report](evaluation.md) and [release checks](ci.md) cover the [recorded demo hosted on Render](https://payday-61px.onrender.com). The [video walkthrough](https://youtu.be/FPMsqcPzTjA) is available. Hackathon submission remains pending.

- Replay evaluation across historical JIPs with ground truth held out from inputs.
- Rate limits, retries, observability, deployment, demo script and video, submission write-up.

**Acceptance:** evaluation report published; fresh clone to running demo with documented steps.

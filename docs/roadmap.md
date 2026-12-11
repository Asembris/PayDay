# Roadmap and acceptance criteria

Each milestone lands on its own branch and is merged only after review.

## M1 — Foundation & factual grounding (this branch)

- [x] Git initialised; `.gitignore` committed before any other file; `main` pushed.
- [x] Monorepo: FastAPI/Python backend (uv), React/TS frontend (Vite), LangGraph foundation, tests.
- [x] Live verification of OpenAI (both configured models, structured output), CoinGecko Pro,
      Helius (RPC, DAS, Enhanced Transactions) and Jupiter (quote, price v3). Report:
      `docs/evidence/api-verification.json` (redacted).
- [x] JIP-5, JIP-20, JIP-41 researched with governance and execution status from chain:
      `docs/governance/jito-jips.md`.
- [x] Three reproducible demo cases with primary-source evidence: `data/demo_cases/`.
- [x] Typed contracts for obligations, holdings, market data, policies, funding plans, provenance.
- [x] `.env.example`, locked dependencies (`uv.lock`, `package-lock.json`), foundational tests.

**Acceptance:** `uv run pytest`, `ruff check`, `mypy --strict src`, `npm test`, `tsc` and
`vite build` pass; live tests pass with `PAYDAY_LIVE_TESTS=1`; secret guard passes.

## M2 — Live treasury and market ingestion

- Holdings ingestion by owner and slot (SOL, SPL, Token-2022), mint allow-list, exclusion log.
- Price ingestion (CoinGecko spot, on-chain, historical, range/TWAP) with Jupiter cross-check.
- Jupiter quotes sized to shortfalls; quote age and divergence checks.
- Governance ingestion: proposals plus executed payload decoding (token and system transfers).

**Acceptance:** replay cases rebuild holdings and prices at their slot from APIs alone and match
the committed evidence; live case snapshots reproduce within one slot window; recorded-response
tests run offline.

## M3 — Deterministic readiness engine

- Funding planner over the contracts; policy evaluation producing `PolicyFinding`s.
- USD obligations priced under their pricing rule (spot, 7-day TWAP); unspecified rule ⇒
  `undetermined` with the range across candidate rules shown.
- Property tests: conservation of amounts, monotonicity in holdings, no float paths.

**Acceptance:** JIP-5 and JIP-20 replays return `ready`; JIP-41 returns a verdict per obligation
plus blockers (not approved, payee unknown, pricing rule unspecified); identical inputs give
byte-identical plans.

## M4 — Agent narrative and verification

- LangGraph nodes for explanation (primary model) and claim verification (verifier model) using
  structured outputs; every sentence maps to evidence ids.
- Monitoring loop for proposals entering voting.

**Acceptance:** zero unverifiable claims in generated reports on all demo cases; adversarial
tests (contradictory forum vs chain) are surfaced, not smoothed over.

## M5 — Product and submission

- Frontend: case view, readiness timeline, evidence drawer, policy editor.
- Demo script, video and submission write-up.

**Acceptance:** a judge can reproduce every number from the UI's evidence links.

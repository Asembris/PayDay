# Payday

Payday is an autonomous **Solana treasury payment-readiness agent**. Given a DAO's obligations
(governance-approved or proposed payments) and its on-chain treasury, it answers one question with
evidence: *can this treasury settle what it owes, in the asset it owes, when it owes it, within
policy, and what is still unknown?*

Payday is an adaptive agent: it investigates, selects tools, plans, verifies and revises within
fixed bounds. It may build **unsigned** transactions and simulate them (M4), but it never holds
keys, never signs and never broadcasts. Plans and drafts are structurally non-executable
(`executable`, `signed` and `broadcast` are `Literal[False]`).

Built for the CoinGecko × Superteam Long Tail hackathon, AI Agents track.

## Status

M7.5 adds a parallel, offline CI pipeline behind a release gate. It covers quality and coverage, full-stack Playwright with accessibility checks, Lighthouse, bundle budgets, a hardened container with Trivy, secret, dependency and workflow scanning, SAST and a Payday Offline Assurance job that reproduces the financial, adversarial, authorization and simulation claims. [Pipeline, measurements and limitations](docs/ci.md)

M6.5 verifies atomic multi-source payments, exports fixed Jito governance instructions and gates live investigations behind an isolated deployment budget. [Measured results, recordings and deployment setup](docs/backend-hardening.md)

M6 independently verifies investigation reports with Astra and deterministic rechecks. Rejected claims return to the planner for up to two revisions. See the [verification results and recorded corrections](docs/verification.md).

M5 investigates treasury addresses, Jito proposals and hypothetical payments through a bounded LangGraph tool loop. See the [agent API, measured costs and four recorded investigations](docs/adaptive-agent.md).

M4 prepares unsigned funding and payment messages and verifies their simulated mainnet balance
changes. The [transaction simulation report](docs/transaction-simulation.md) includes a funded
payment and a payment blocked by account creation costs.

M3 evaluates all four governance cases and compares policy-compliant funding alternatives.
The recorded live example funds a hypothetical USDC payment using treasury holdings and captured
Jupiter routes. See the [funding engine and reproducible results](docs/funding-engine.md).

M2 implements read-only evidence ingestion and a reproducible TipRouter rent replay.
The December 2024 case compares a governance request to unstake 25,000 JitoSOL with the paying
address's 5.580575029 native SOL. See [demo cases](docs/demo-cases.md) and
[evidence endpoints](docs/api-capabilities.md).

## Layout

```
backend/            FastAPI + LangGraph service (Python 3.12, uv)
  src/payday/
    contracts/      Typed Pydantic contracts: obligations, treasury, market, policy, funding, evidence
    agent/          LangGraph orchestration (deterministic audit graph in M1)
    integrations/   HTTP client factory, SPL Governance decoder
    money.py        Deterministic Decimal arithmetic (floats rejected)
  scripts/          Live read-only verification and evidence capture
  tests/            pytest suite (live tests opt-in)
frontend/           React + TypeScript (Vite, Vitest); talks only to the backend
data/demo_cases/    Reproducible, evidence-backed treasury cases
docs/               Architecture, scope, roadmap, governance research, evidence snapshots
```

## Quick start

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20+.

```bash
cp .env.example .env            # fill in keys
cd backend && uv sync
uv run pytest                   # offline suite
uv run python scripts/rebuild_tiprouter.py   # compare historical inputs and held-out outcome to mainnet
PAYDAY_LIVE_TESTS=1 uv run pytest -m live   # read-only live checks
uv run python scripts/verify_apis.py        # writes docs/evidence/api-verification.json
uv run uvicorn payday.main:app --reload     # http://127.0.0.1:8000/api/health

cd ../frontend && npm ci && npm run dev     # http://localhost:5173 (proxies /api)
npm test && npm run typecheck
```

Production-like container (one origin, non-root, persistent SQLite volume, no keys needed for recorded evidence):

```bash
docker compose up --build -d     # http://127.0.0.1:8000
```

Behind TLS-inspecting networks: `UV_NATIVE_TLS=1 uv sync`. The backend verifies certificates
against the OS trust store (`truststore`); verification is never disabled. On Windows, unset
`SSLKEYLOGFILE` if Python aborts with `OPENSSL_Uplink`.

## Engineering rules

- No fabricated data: every figure in a case cites evidence (forum post, on-chain proposal,
  transaction or account, API response) with a locator a third party can re-check.
- Deterministic finance: `Decimal` only, exact base-unit integers on-chain, floats rejected.
- Secrets stay server-side; `tests/test_secrets.py` fails the build if a key value appears in any
  tracked or untracked-unignored file.
- No signing or broadcasting, ever; unsigned drafts and simulation only.

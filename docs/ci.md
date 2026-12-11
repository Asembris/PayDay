# CI/CD and release assurance (M7.5)

One workflow, [`.github/workflows/ci.yml`](../.github/workflows/ci.yml), runs on every push to `main` or `feat/**`, on every pull request and on demand. It needs no secrets, never calls a paid API and works on forks. Eleven jobs run in parallel. A final **release gate** passes only when every required job succeeds.

| Job | What fails the build | Report |
| --- | --- | --- |
| Backend | Ruff lint or format, strict mypy, any offline pytest failure | Test counts and line/branch coverage in the summary; JUnit and coverage XML artifact |
| Frontend | TypeScript (app and E2E), Vitest, production build, [bundle budget](../frontend/bundle-budget.json) | V8 coverage table and bundle budget table |
| E2E | Any Playwright failure, a third-party browser request, an unexpected HTTP error or console error, a serious/critical axe WCAG 2.1 AA violation, or more than 120 s in total | Pass/fail counts and duration; HTML report and traces on failure |
| Lighthouse | Accessibility < 95, best practices < 90 or SEO < 90 on three pages (performance < 70 only warns) | Score table; full reports as an artifact |
| Payday Offline Assurance | Any claim that no longer reproduces from committed evidence | One table row per check |
| Container | Compose validation, image build, runtime smoke test, fixable HIGH/CRITICAL Trivy vulnerabilities, HIGH/CRITICAL Dockerfile misconfigurations | Vulnerability counts split into fixable (gated) and no upstream fix (reported) |
| Secrets | Any gitleaks finding in the full git history | Commits scanned |
| Dependencies | Any known vulnerability in a locked Python package (pip-audit, hashes required), npm high/critical advisories | Tool output |
| Workflows | actionlint (with shellcheck) or zizmor findings | Annotations |
| SAST | Bandit medium or high severity in backend source and scripts | Severity and rule counts; SARIF artifact |
| CodeQL | Python and TypeScript `security-extended` alerts | GitHub code scanning |

Coverage is reported, never gated: Payday's correctness rests on the offline suite, the assurance runner and E2E, not on a percentage.

## Payday Offline Assurance

[`backend/scripts/offline_assurance.py`](../backend/scripts/offline_assurance.py) recomputes published results with the production library and compares them with committed artifacts. It clears every provider key and refuses any outbound socket connection, so it cannot spend money or read live state.

| Pillar | Reproduced |
| --- | --- |
| Financial invariants | Exact base-unit arithmetic; deterministic funding plans for all four governance cases; every recorded model charge recomputed from token usage and rates, with each manifest total matching its calls; no artifact claims signing, broadcast, execution or governance authorization |
| Adversarial evaluation | Six planted lies rejected and the honest control released; all 40 frozen panel decisions re-derived by the deterministic verifier (30/30 flawed reports rejected, 10/10 valid released; Astra alone 19/30) |
| Authorization boundaries | Only the two investigation routes mutate; anonymous, forged-bearer and forged-invitation requests get 401; bodies over 16 KiB get 413; live evidence routes stay closed and the archive stays public |
| Simulation reconciliation | The single-route 100 USDC payment rebuilds and verifies, and its fee-limited variant stays blocked; the atomic two-swap receipt rebuilds byte for byte and credits exactly 60 + 40 USDC while conserving treasury balances |

```sh
cd backend && uv run python scripts/offline_assurance.py
```

## Container

The [multi-stage Dockerfile](../Dockerfile) builds the frontend with Node.js 24, installs the locked backend with uv and copies both into a slim Python runtime. Base images are pinned by digest, and Debian security updates are applied at build time. The service runs as uid 10001 on a read-only root filesystem. FastAPI serves the production bundle and `/api` from one origin (`PAYDAY_STATIC_DIR`). The only writable path is the `/var/lib/payday` volume, which holds the SQLite ledgers. A Python health check probes `/api/health`.

```sh
docker compose up --build -d                       # http://127.0.0.1:8000
docker compose exec payday python -m payday.agent.deployment \
  --new-ledger /var/lib/payday/deployment.sqlite3 --authorize-budget-usd 5   # optional, once
bash .github/scripts/container-smoke.sh payday:local                         # runtime assurance
```

Compose adds `cap_drop: ALL` and `no-new-privileges`, and binds to loopback. Provider keys and deployment settings come from the operator's environment and never enter the image (see [deployment](backend-hardening.md#deployment-spending--pass-for-a-shared-durable-volume)).

## Supply chain

- Every action is pinned to a commit SHA resolved from the upstream tag, with the version in a comment.
- gitleaks, actionlint and Trivy are downloaded from GitHub releases and checked against pinned SHA-256 values. zizmor, Bandit and pip-audit are run with pinned `uvx` versions. Lighthouse CI is pinned through `npx`.
- The workflow defaults to `permissions: {}`. Each job requests `contents: read`; only CodeQL adds `security-events: write`. Checkouts do not persist credentials.
- npm, uv, Playwright browsers, Docker layers and the Trivy database are cached.

**CodeQL eligibility.** Code scanning is free for public repositories, but a private repository needs GitHub Code Security. The CodeQL job runs automatically when the repository is public, or when the repository variable `CODEQL_ENABLED` is `true`. Otherwise it is skipped, and the release gate records it as not eligible. Bandit always provides Python SAST.

**gitleaks exception.** [`.gitleaks.toml`](../.gitleaks.toml) keeps the default rules and exempts only base58 values in the `amm_key`, `token_account` and `governing_token_mint` fields. All 189 historical matches were verified to decode as 32-byte Solana public keys.

## Run the pipeline locally

```sh
cd backend && uv sync --locked && uv run ruff check . && uv run ruff format --check . \
  && uv run mypy src && uv run pytest --cov && uv run python scripts/offline_assurance.py
cd ../frontend && npm ci && npm run typecheck && npm run test:coverage && npm run build \
  && npm run size && npx playwright install chromium && npm run e2e
```

## Measured locally (Windows 10, Docker Desktop, warm caches)

| Step | Time | Result |
| --- | ---: | --- |
| Backend lint, format, mypy | 3 s | clean |
| Backend tests with coverage | 24 s | 220 passed, 17 live tests skipped; 85.9% lines, 69.7% branches |
| Frontend install, typecheck, tests, build | 22 s | 27 passed; 31.9% lines |
| Bundle budget | < 1 s | entry 80.5 kB, three.js 127.3 kB, total JS 243.7 kB gzip |
| Playwright E2E | 33 s | 22 passed (16 desktop, 6 mobile) |
| Lighthouse, three pages | 56 s | performance 88–94, accessibility 100, best practices 96–100, SEO 100 |
| Offline assurance | 3 s | 10/10 checks |
| Docker build (cold / cached layers) | 66 s / 37 s | 416 MB unpacked |
| Container smoke | 19 s | 12 checks passed |
| Trivy image (first DB download) | 2 min 7 s | 0 fixable HIGH/CRITICAL; Dockerfile misconfigurations 0 |
| gitleaks, 99 commits | 1 s | no leaks |
| pip-audit / npm audit | 20 s / 2 s | 0 known vulnerabilities |
| actionlint, zizmor (pedantic) | < 2 s | no findings |
| Bandit | 11 s | 0 high, 0 medium, 36 low |

## Known limitations

- Trivy reports 2 CRITICAL and 69 HIGH Debian vulnerabilities with no fixed package yet, including SQLite CVE-2025-7458 and zlib CVE-2023-45853 (marked will-not-fix). The gate fails only on fixable findings, so newly fixed packages break the next build and prompt a rebuild.
- `apt-get upgrade` makes the runtime layer depend on the build date; the base digest and Python dependencies stay pinned.
- Lighthouse performance scores on shared runners vary, so performance only warns.
- E2E covers recorded and offline behaviour. Authorized live runs need deployment secrets and are still covered by the opt-in live tests.

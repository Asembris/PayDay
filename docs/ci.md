# CI/CD and release assurance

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
| CodeQL | An eligible Python or JavaScript/TypeScript analysis job fails or is skipped | GitHub code scanning |

Coverage is reported, never gated: Payday's correctness rests on the offline suite, the assurance runner and E2E, not on a percentage.

## Payday Offline Assurance

[`backend/scripts/offline_assurance.py`](../backend/scripts/offline_assurance.py) recomputes published results with the production library and compares them with committed artifacts. It clears every provider key and refuses any outbound socket connection, so it cannot spend money or read live state.

| Pillar | Reproduced |
| --- | --- |
| Financial invariants | Exact base-unit arithmetic; deterministic funding plans for all four governance cases; every recorded OpenAI model charge recomputed from token usage and rates, with each manifest total matching its calls; no artifact claims signing, broadcast, execution or governance authorization |
| Adversarial evaluation | Six planted lies rejected and the honest control released; all 40 frozen panel decisions re-derived by the deterministic verifier (30/30 flawed reports rejected, 10/10 valid released; Astra alone 19/30) |
| Authorization boundaries | Only the two investigation routes mutate; anonymous, forged-bearer and forged-invitation requests get 401; bodies over 16 KiB get 413; live evidence routes stay closed and the archive stays public |
| Simulation reconciliation | The single-route 100 USDC payment rebuilds and verifies, and its fee-limited variant stays blocked; the atomic two-swap receipt rebuilds byte for byte and credits exactly 60 + 40 USDC while conserving treasury balances |

```sh
cd backend && uv run python scripts/offline_assurance.py
```

## Container

The [multi-stage Dockerfile](../Dockerfile) builds the frontend with Node.js 24, installs the locked backend with uv and copies both into a slim Python runtime. Base images are pinned by digest, and Debian security updates are applied at build time. The service runs as uid 10001. Compose and the smoke test enforce a read-only root filesystem. FastAPI serves the production bundle and `/api` from one origin (`PAYDAY_STATIC_DIR`). Compose supplies temporary storage at `/tmp` and a persistent volume at `/var/lib/payday` for SQLite. Both Uvicorn and the Python health check use `PORT` (default 8000).

```sh
docker compose up --build -d                       # http://127.0.0.1:8000
docker compose exec payday python -m payday.agent.deployment \
  --new-ledger /var/lib/payday/deployment.sqlite3 --authorize-budget-usd 5   # optional, once
bash .github/scripts/container-smoke.sh payday:local                         # runtime assurance
```

Compose adds `cap_drop: ALL` and `no-new-privileges`, and binds to loopback. Provider keys and deployment settings come from the operator's environment and never enter the image (see [deployment](backend-hardening.md#deployment-spending--pass-for-a-shared-durable-volume)).

## Render Free · recorded mode

The [hosted demo](https://payday-61px.onrender.com) serves the UI and recorded evidence without live provider access. The root [Blueprint](../render.yaml) defines a single Docker web service from `main`, with `plan: free` and health path `/api/health`. It requests no secrets, disks, databases, deployment hooks or additional services.

- The Blueprint specifies `autoDeployTrigger: checksPass` for [Render's CI integration](https://render.com/docs/deploys#integrating-with-ci). Automatic deploys follow checks on the linked branch. Render counts neutral and skipped checks as passing. The GitHub workflow retains its own aggregate release gate. No checks means no automatic deploy.
- [Free instances](https://render.com/docs/free) can spin down after 15 idle minutes. Allow for cold starts and shared workspace usage limits. Local file changes can disappear on replacement. Leave invitations, provider credentials and live spending disabled here. An authorized live installation needs [durable accounting](backend-hardening.md#deployment-spending--pass-for-a-shared-durable-volume).
- `GET /api/investigations/availability` returns two capability flags, `reads` and `investigations`. Both are false here. The endpoint makes no provider requests and grants no authorization. On a configured installation, a true flag does not reserve capacity or guarantee remaining quota.

Validate locally from the repository root using the [public schema](https://render.com/schema/render.yaml.json) and [Blueprint reference](https://render.com/docs/blueprint-spec). This checks file structure only. It does not contact the workspace or confirm available capacity.

```sh
uv run --no-project --with pyyaml --with jsonschema python -c "import json, pathlib, urllib.request, yaml, jsonschema; jsonschema.validate(yaml.safe_load(pathlib.Path('render.yaml').read_text()), json.load(urllib.request.urlopen('https://render.com/schema/render.yaml.json', timeout=30)))"
```

## Supply chain

- Every action is pinned to a commit SHA resolved from the upstream tag, with the version in a comment.
- gitleaks, actionlint and Trivy are downloaded from GitHub releases and checked against pinned SHA-256 values. zizmor, Bandit and pip-audit are run with pinned `uvx` versions. Lighthouse CI is pinned through `npx`.
- The workflow defaults to `permissions: {}`. Each job requests `contents: read`; only CodeQL adds `security-events: write`. Checkouts do not persist credentials.
- npm, uv, Playwright browsers, Docker layers and the Trivy database are cached.

**CodeQL eligibility.** Code scanning is free for public repositories, but a private repository needs GitHub Code Security. The CodeQL job runs automatically when the repository is public, or when the repository variable `CODEQL_ENABLED` is `true`. Otherwise it is skipped, and the release gate records it as not eligible. Bandit always provides Python SAST.

The first eligible workflow run after publication requires both CodeQL analyses. The workflow uploads `security-extended` results to GitHub. Its release gate checks job completion. Blocking a merge on individual alerts depends on repository rules.

**gitleaks exception.** [`.gitleaks.toml`](../.gitleaks.toml) keeps the default rules and exempts only base58 values in the `amm_key`, `token_account` and `governing_token_mint` fields. All 189 historical matches were verified to decode as 32-byte Solana public keys.

## Run the pipeline locally

```sh
cd backend && uv sync --locked && uv run ruff check . && uv run ruff format --check . \
  && uv run mypy src && uv run pytest --cov && uv run python scripts/offline_assurance.py
cd ../frontend && npm ci && npm run typecheck && npm run test:coverage && npm run build \
  && npm run size && npx playwright install chromium && npm run e2e
```

## M8 clean checkout · December 13, 2026

Windows with Docker Desktop, Node 24 and Python 3.12. Provider keys were absent. A fresh temporary directory resolved a Windows permission error in pytest fixture setup.

| Step | Result |
| --- | --- |
| Backend | Ruff lint and formatting, strict mypy passed. 244 passed, 17 opt-in live tests skipped. 86.5% lines and 70.4% branches. |
| Frontend | Typecheck, 30 tests and production build passed. 244.4 kB gzip JS including 80.8 kB entry and 127.3 kB Three.js. |
| Playwright | 24 passed across desktop and mobile, including axe checks. |
| Offline assurance | 10/10 passed. Funding, simulation and multi-swap demos replayed offline. |
| Container | 14 smoke checks including credential-free mode, port override and persistent local ledger. |
| Resource check | A separate local run at 0.1 CPU and 512 MiB returned health after about 24.5 s, served all 19 recordings and sampled 82.36 MiB in use. This single sample is neither peak memory nor a hosted startup measurement. |

Use the [workflow run for the relevant commit](https://github.com/Asembris/PayDay/actions/workflows/ci.yml) for Lighthouse and scanner results. Vulnerability databases change independently of this repository.

## Known limitations

- Trivy reports unfixed Debian vulnerabilities separately. The gate fails on fixable HIGH or CRITICAL findings and HIGH or CRITICAL Dockerfile misconfigurations.
- `apt-get upgrade` makes the runtime layer depend on the build date; the base digest and Python dependencies stay pinned.
- Lighthouse performance scores on shared runners vary, so performance only warns.
- E2E covers recorded and offline behaviour. Authorized live runs need deployment secrets and are still covered by the opt-in live tests.

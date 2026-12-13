# NVIDIA provider and evaluation

**Deployment decision on December 13, 2026 — NO-GO for production.** Both live scenarios reproduced their intended outcomes twice. The independent reviewer missed 19 of 30 mutations, including every citation substitution. The deterministic checks caught all of them. Request limits are enforced, but the dollar cost and service availability are unverified.

## Select the provider

Set these values on the backend in the repository-root `.env` or process environment. Supply `NVIDIA_API_KEY` through the backend secret store. Live scenarios also need the existing Helius and CoinGecko credentials. Restart the backend after changing providers.

```dotenv
LLM_PROVIDER=nvidia
NVIDIA_CALL_LIMIT=100
NVIDIA_RUN_LIMIT=24
```

- `openai` remains the default with its existing Sol and Astra configuration and USD reservations. Provider selection is server-side. There is no fallback. Recorded OpenAI investigations keep their original model IDs and charges.
- `nvidia` sends strict JSON Schema chat completions only to `https://integrate.api.nvidia.com/v1/chat/completions`. The planner is `nvidia/nemotron-3.5-lightning-30b-a3b`. The independent reviewer is `nvidia/nemotron-3-ultra-550b-a55b`. Ultra receives the candidate and evidence in a separate request. It cannot select tools.
- The planner selects from current actions and observation IDs. Local checks reject duplicate keys, extra fields, invalid choices, wrong model IDs, truncated results and inconsistent usage. Deterministic calculations, receipt reconciliation, replay boundaries and the two-revision limit still apply. Both the independent model and the deterministic checks must accept before publication.
- The development ceiling is cumulative across restarts in `.payday/nvidia-usage.sqlite3`. The default is zero. The example authorizes **100 total attempts**, including prior usage in that database. The per-run ceiling defaults to 24 and cannot exceed 27. Each request is limited to 32,000 serialized bytes and 512 output tokens. Each retry consumes a new reservation. A timeout or unusable response never refunds an attempt.
- The API reports `provider`, `nvidia_requests` and nullable per-call `cost_usd`. Zero OpenAI expenditure means no OpenAI charges. NVIDIA dollar pricing was unavailable. The request's `max_cost_usd` controls OpenAI only. Do not rely on it to cap NVIDIA charges.

### Separate deployment allowance

The development ceiling cannot authorize live HTTP investigations. A new NVIDIA-only installation would require an explicit allowance such as the following, plus the [deployment identity, invitation and server authorization](backend-hardening.md#deployment-spending--pass-for-a-shared-durable-volume).

```sh
uv run python -m payday.agent.deployment --new-ledger /var/lib/payday/deployment.sqlite3 --authorize-budget-usd 0 --authorize-nvidia-calls 100
```

This example disables OpenAI spending. Existing OpenAI-only ledgers have no NVIDIA authorization. Never delete or recreate an active ledger to change providers. The same durable volume, admission leases, rate limits and worker deadline apply. Each NVIDIA attempt is recorded under a SQLite write lock before transmission. No deployment was provisioned for this evaluation.

## Model selection

The account catalog listed 33 models. Eight received one strict schema probe. Gemma 3 12B returned HTTP 404, Bolt E4B returned 400, Kimi K3.1 Pro returned 503 and GLM 5.3 Flash timed out. Four reached the [synthetic screening tasks and individual results](../data/nvidia/screen.json). These checks preceded the frozen evaluation.

| Model | Correct actions | Correct reviews | Valid outputs | Median action / review (ms) |
| --- | ---: | ---: | ---: | ---: |
| Nemotron 3.5 Lightning | 6/6 | 3/6 | 12/12 | 352 / 312.5 |
| Nemotron 3 Ultra | 6/6 | 3/6 | 12/12 | 1054.5 / 1109.5 |
| Nemotron 3.5 Super VL | 5/6 | 1/6 | 7/12 | 586 / 63 |
| Mistral Large 4 | 4/6 | 0/6 | 4/12 | 12133 / 20101.5 |

Each model saw six action menus then six single-claim reviews. A review counted as correct if its support or rejection matched the label. Failures counted as incorrect and their elapsed times are included. Five fast HTTP 429 responses skewed Super VL latency. Its initial probe also returned a different model identifier. Mistral timed out eight times. The screen used temperature zero, a 512-token ceiling, a 20-second HTTP timeout, two seconds between tasks per model and up to three models concurrently. Lightning was the fastest reliable planner. Ultra tied its review accuracy and was the only other candidate returning all twelve structured responses. This small screen establishes no general quality ranking.

## Frozen panel

The [original 40 candidates](../data/hardening/panel.json), evidence hashes, labels and verifier instructions were unchanged. The reviewer never saw the expected labels or deterministic decisions. The [Astra comparison](../data/hardening/scores.jsonl) is historical. No live OpenAI requests were made.

| Method | Valid accepted | Mutations rejected | False accepts | False rejects |
| --- | ---: | ---: | ---: | ---: |
| Deterministic | 10/10 | 30/30 | 0 | 0 |
| Recorded Astra alone | 10/10 | 19/30 | 11 | 0 |
| [Ultra alone](../data/nvidia/scores.jsonl) | 10/10 | 11/30 | 19 | 0 |
| Deterministic plus Ultra | 10/10 | 30/30 | 0 | 0 |

Ultra returned 40 decisions in 40 attempts, with median latency 2.102 s versus the historical 2.7425 s for Astra. Ultra used 103,108 input and 1,063 output tokens. It missed ten citation substitutions, four omitted claims, three scope changes and two other unsupported claims. On the original held-out subset it accepted all three controls and caught three of nine mutations. Combined review caught nine of nine. The incremental detection count was zero on this canonical panel. The evaluation does not establish safety for arbitrary reports.

## Live investigations

Both objectives were **hypothetical 100 USDC payments** against real Jito treasury data. The first SOL route exceeded the supported swap scope. The agent diagnosed the failure, obtained direct JTO and JitoSOL quotes and replanned. A fresh plan had to pass its own unsigned atomic simulation. No signing, authorization, proposal submission, broadcast or payment occurred.

| Capture | Slot | NVIDIA attempts | Time | Observed outcome |
| --- | ---: | ---: | ---: | --- |
| [Recovery](../data/nvidia/payment.json) | 481009085 | 17 | 20.171 s | 97.062375 USDC proceeds, floor 96.577064, simulated credit 100 |
| [Fee cap](../data/nvidia/rent.json) | 481009192 | 19 | 21.735 s | Blocked at 759,475 lamports against 300,000 |
| [Recovery repeat](../data/nvidia/payment-repeat.json) | 481012376 | 17 | 44.015 s | 97.074079 USDC proceeds, floor 96.588709, simulated credit 100 |
| [Fee cap repeat](../data/nvidia/rent-repeat.json) | 481012481 | 19 | 20.421 s | Blocked at 759,475 lamports against 300,000 |

The final recovery used 461.791446137 JTO and 0.334205008 JitoSOL. Starting with 4 USDC, the treasury retained 1.074079 USDC after the simulated credit. The bank showed 5,000 lamports in fees and 754,475 in account rent. The tighter policy allowed 100,000 per operation across three operations. A verified blocked report confirms that the policy prevented release.

[Four earlier development trials](../data/nvidia/earlier-runs.json) include an incompatible usage parser, premature termination and routes that failed account or liquidity checks. The adapter now treats absent OpenAI cache-write categories as zero, a new plan must seek a receipt before finishing, and recovery requests direct routes. The account, liquidity and fee checks were retained. Live routes, latency and recipient account state can change.

Development and evaluation used 56 pre-integration inference attempts (8 probes and 48 screening tasks) and 175 ledger reservations including retries and regression runs. Usage was available for 171 reservations, totaling 307,083 input and 4,270 output tokens. Four reservations have no settled usage. Token counts exclude the pre-integration screen. No deployment quota was used.

## Reproduce from `backend/`

Offline checks need no credentials.

```sh
uv run python scripts/summarize_panel.py
uv run python scripts/summarize_panel.py --nvidia ../data/nvidia/scores.jsonl
uv run pytest tests/test_nvidia.py tests/test_nvidia_records.py tests/test_hardening_panel.py
```

The following commands consume NVIDIA attempts. Confirm the server settings and remaining development allowance first. Scoring resumes by ID in `.payday/nvidia-panel.jsonl`, preserving failures. Use a clean evaluation workspace for a separate run. Never regenerate the frozen candidates. The demos write to `.payday/investigations/`.

```sh
LLM_PROVIDER=nvidia uv run python scripts/hardening_panel.py score
LLM_PROVIDER=nvidia uv run python -m payday.agent.demo payment
LLM_PROVIDER=nvidia uv run python -m payday.agent.demo rent
```

# Evidence ledger for the README

Every number in the [README](../README.md) is listed here with the committed artifact that supports it and the command that reproduces it offline. Commands run from `backend/` unless stated. None of them needs a key or network access.

## Provenance labels

| Label | Meaning | Can it change? |
| --- | --- | --- |
| **Hypothetical** | A payment objective invented for the demo, paid to an address Payday chose. No governance body approved it. | Not applicable |
| **Recorded** | Observations or investigations captured on Solana mainnet on December 11, 2026, committed to `data/` and replayed exactly. | No |
| **Historical** | A governance case evaluated only with evidence observable at its cutoff. What happened afterwards is held out. | No |
| **Live** | A fresh provider read or investigation. Needs keys, or a judge invitation on a deployment. | Yes: prices, routes and verdicts move |
| **Simulated** | An unsigned message run with `simulateTransaction` and `sigVerify: false`. Nothing was signed or sent. | Only by a new simulation |

## Claims

| README claim | Evidence | Reproduce |
| --- | --- | --- |
| Two swaps and two payments settle in one atomic message at slot 480,294,699, using 302,857 compute units | [`multiswap-reserves.json`](../data/hardening/multiswap-reserves.json) · [write-up](backend-hardening.md#atomic-funding-and-settlement--pass) | `uv run python scripts/multiswap_demo.py` |
| 312.593594396 JTO + 0.658705394 JitoSOL became 98.513969 USDC against a 98.017307 minimum; recipients gained exactly 60 and 40 USDC; fee 5,000 and rent 1,508,950 lamports | same | `uv run python scripts/offline_assurance.py` (atomic receipt check) |
| The agent recovered from a rejected route and verified a hypothetical 100 USDC payment in 14 decisions, 32.9 s, $0.0416 | [`payment-5064….json`](../data/investigations/payment-5064ace610e44829a9bfdb83bfb3839b.json) · [write-up](adaptive-agent.md#recorded-investigations) | `uv run pytest -m "not live" tests/test_investigation_records.py` |
| With a tighter fee allowance the same objective was blocked at 759,475 lamports against 200,000 | [`rent-68bd….json`](../data/investigations/rent-68bdf435359f4c7bb38fe57408564bed.json) · [simulation record](../data/simulation/hypothetical-usdc.json) | `uv run python -m payday.simulation_demo` |
| Six planted lies rejected, the unaltered control accepted | [`adversarial-5261….json`](../data/verification/adversarial-5261ef70cd8d450dbd06a744b0741b51.json) · [write-up](verification.md#verification-errors-and-revisions) | `uv run python scripts/offline_assurance.py` |
| Frozen 40-report panel: deterministic and combined review accepted 10/10 valid and rejected 30/30 mutated reports; Astra alone rejected 19/30 | [`panel.json`](../data/hardening/panel.json) · [`scores.jsonl`](../data/hardening/scores.jsonl) | `uv run python scripts/summarize_panel.py` |
| One initial false rejection in seven clean reports; both revision paths completed in one round | [revision trace](../data/verification/intentionally-mutated-revision-e15f85f7b97d422484eee57a1f5ff5eb.json) · [write-up](verification.md#verification-errors-and-revisions) | `uv run pytest -m "not live" tests/test_verification_records.py` |
| JIP-20 is ready at its cutoff for 2,827.801435757 native SOL while the forum mentions JitoSOL | [`jip20-d776….json`](../data/verification/jip20-d776c89b43d649f3b9306a3d89220192.json) · [demo cases](demo-cases.md) | `uv run pytest -m "not live" tests/test_cases.py tests/test_verification_records.py` |
| JIP-41's vault held 693,249.05 JTO against roughly 742,000 JTO mentioned in the forum | [`jip41-54d7….json`](../data/verification/jip41-54d70cb73abd4a9e92901ef013d61e0f.json) | same |
| Model spend: $0.6353693 (192 calls) + $1.2349303 (133) + $1.0175784 (64) = $2.887878 across 389 calls | [M5](../data/investigations/expenditure.json) · [M6](../data/verification/expenditure.json) · [M6.5](../data/hardening/expenditure.json) | `uv run python scripts/offline_assurance.py` (charge recomputation) |
| Treasury of $7,815,951.01 indicative value, JTO unpriced in that reading | [`hypothetical-usdc.json`](../data/funding/hypothetical-usdc.json) and the overview screenshot | Open the overview in the container |
| 10/10 offline assurance checks, 220 backend tests, 22 E2E tests, Lighthouse accessibility 100 | [CI and measurements](ci.md) | See [Run the pipeline locally](ci.md#run-the-pipeline-locally) |
| No signing or broadcast path in source | [`test_no_signing.py`](../backend/tests/test_no_signing.py) and `Literal[False]` contracts | `uv run pytest tests/test_no_signing.py` |

# Independent verification

A verified report answers a payment-readiness question within its stated scope. A payment can have a verified **blocked** verdict. A successful mainnet bank simulation establishes the effects of an unsigned message at its recorded slot. Governance authorization and execution remain separate facts.

## How review works

1. The investigation builds a short report with a scope, verdict, material claims grouped by section, next actions and evidence references.
2. The verifier rebuilds the evidence for those claims. It reruns M3 with the original inputs, cutoff and policy. For an M4 result it validates receipt digests, rebuilds the unsigned message, checks quote freshness at each bank observation, and reconciles the RPC account changes, minimum output, fees and rent. Pinned governance comparisons use numbered forum extracts, decoded instructions and slot-bounded balances. The verifier receives the exhibits and candidate in a separate request to Astra (OpenAI Responses) or Ultra ([NVIDIA Chat Completions](nvidia.md)). It receives neither planner dialogue nor evaluation outcomes.
3. The reviewer must return a decision on the header and every submitted claim. Exact checks also reject omitted material claims, mismatched amounts or identities, substituted exhibits and changes to the scope or recommended actions. Both checks must pass. A malformed model decision cannot approve a report.
4. A rejected claim returns to the LangGraph planner with its ID and correction. The planner can investigate available evidence, rebuild the report from source records, or escalate. The shared deadline, immutable policy, step limit and spending guard still apply. At most two revision rounds follow the initial review. A corrupt receipt, expired budget or unresolved final rejection withholds the report.

`POST /api/investigations` and `POST /api/investigations/stream` use the existing request schema. The result adds `verification_status`, `reviews`, `verification_evidence` and `report`. Claim evidence IDs resolve to local exhibits, whose `source_ids` point to the underlying evidence or receipt digests. A stream emits `verifying`, `reviewed` and, when necessary, `revising` events before the terminal result. A review records the rejected claim, reason, correction and metered model call. The new runtime publishes a final report only on verification. Historical M5 results deserialize as `unverified`.

## Recorded acceptance cohort

These OpenAI results were recorded on December 11, 2026. See the [final evaluation](evaluation.md) for the later NVIDIA comparison. The four pinned investigations used only evidence admissible at their respective cutoffs. The live payment objectives were deliberately hypothetical and used observed treasury accounts. Times below include planning, provider calls, simulation where applicable and verification.

| Investigation | Verified result | End-to-end time | Model cost |
| --- | --- | ---: | ---: |
| [JIP-5](../data/verification/jip5-7abd2a4f24ab4d2abb4189c74101f4f1.json) | Blocked. The JTO requirement resolved, but the partial inventory could not establish the 100,000-lamport fee allowance. | 13.875 s | $0.0278176 |
| [JIP-8](../data/verification/jip8-385f9321406b46dfbb125c1e8d8d6654.json) | Blocked. Approval, payee, historical executable liquidity and verified redemption terms were missing. | 10.390 s | $0.021366 |
| [JIP-20](../data/verification/jip20-d776c89b43d649f3b9306a3d89220192.json) | Ready at cutoff for 2,827.801435757 native SOL. The forum passage refers to 2,828 JitoSOL. | 19.280 s | $0.050846 |
| [JIP-41](../data/verification/jip41-54d70cb73abd4a9e92901ef013d61e0f.json) | Blocked. Three proposed budgets lacked approval, identified payees and a USD fixing. The external vault held 693,249.05 JTO against the approximately 742,000 JTO mentioned in the forum. | 17.469 s | $0.0391997 |
| [New 37.25 USDC objective](../data/verification/unseen-b7eebdaded7d4888af5ae68f4911e98a.json) | Verified atomic simulation. At slot 480277472 the treasury spent 221.668704446 JTO and received 34.167680 USDC against a 33.984769 USDC minimum. With 4 USDC initially held, the simulation credited the requested 37.25 USDC and left 0.917680 USDC. Fee and rent were 5,000 and 754,475 lamports. | 33.436 s | $0.0908815 |
| [New direct 1.75 USDC objective](../data/verification/direct-284b388629f7495491e167d0ad29dfbc.json) | Verified unsigned direct payment from existing USDC. | 10.764 s | $0.035246 |

An earlier run of the same 37.25 USDC objective returned a verified **blocked** verdict in 38.063 seconds. Its captured quote block time postdated the response. The two observations use different live inputs. [Earlier trace](../data/verification/unseen-8ce1e65ba94244b79610eecc1636a072.json)

## Verification errors and revisions

The final paired panel used one recorded M5 payment. Six drafts each changed one claim while preserving the genuine source data. The changes asserted a fabricated amount, substituted a genuine but unrelated citation, changed the asset, asserted stale liquidity remained executable, asserted governance approval, or described a simulation as execution. Astra rejected all six before correction. The unaltered control passed. Panel false acceptances were **0/6** and false rejections **0/1**. Median review latency including local recomputation was **2.514 seconds** across the seven trials, which together cost **$0.292342**. [Paired trial records](../data/verification/adversarial-5261ef70cd8d450dbd06a744b0741b51.json)

Including the six clean end-to-end reports with that control gives **one initial false rejection in seven clean reports**. Astra rejected the JIP-5 header, then accepted the source-backed blocked verdict after a rebuild. In a separate deliberately mutated JIP-20 run, Astra rejected a claim of an already-executed JitoSOL reimbursement. Sol selected `rebuild_report`. The corrected report stated a native SOL requirement at the cutoff and retained the discrepancy. The genuine verifier flagged the execution interpretation on round zero and accepted round one. **Both revision paths completed in one round (2/2)**. The final six clean reports contained **17 material claims**. The recorded cohort contained no unsupported accepted claim. These counts describe this finite set of controlled report formats. [Correction trace](../data/verification/intentionally-mutated-revision-e15f85f7b97d422484eee57a1f5ff5eb.json)

A separate live regression repeat falsely rejected the valid recorded swap receipt as a wrong-asset claim. The receipt exhibit now names both the input and minimum-output asset, mint and raw quantity explicitly. The final live suite passed. Two earlier full-suite attempts also encountered transient Jupiter price-read failures on the existing M4 check. These live-suite repeats are outside the paired-panel error rates.

## Spend and reproduction

The shared SQLite ledger measured **$1.2349303** of additional M6 model use across **133 calls**, with zero outstanding reservations. The 92 Sol decisions cost $0.2206335 and 41 Astra calls cost $1.0142968, including the planner's difficult decisions. Totals include calibration, adversarial trials, corrections and live-suite retries. This is provider-reported token usage valued at published standard rates. The M6 development ceiling was the committed M5 baseline plus $2. M6.5 added a separate development allowance and isolated deployment accounting. [M6 call ledger](../data/verification/expenditure.json) · [Model pricing](https://developers.openai.com/api/docs/pricing)

From `backend/`, run `uv run pytest -m "not live"` to validate the reports and replay the bank receipts without external calls. For a new paid evaluation, `uv run python scripts/evaluate_verification.py unseen` runs the 37.25 USDC objective. Targets also include the four JIPs, `direct`, `adversarial` and `revision`. The latter two inject mutations exclusively in the evaluation process. Fresh traces go to `.payday/verification/`. All target calls share the remaining budget. Fresh market observations and model decisions can produce different verdicts.

Verification inherits the Jito and asset scope of the existing tools. A pinned primary record can establish only what its cutoff and completeness support. The semantic reviewer can reject valid wording, and exact checks intentionally require the controlled report representation. The verifier audits captured provider data and cannot independently establish the truth of a compromised upstream provider.

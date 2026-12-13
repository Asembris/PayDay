# Final evaluation of payment readiness

**December 13, 2026 · Recorded evidence.** One of three historical Jito cases had sufficient evidence to establish readiness. The strongest funding demonstration is a hypothetical payment that recovered from a rejected route and passed an unsigned simulation. No supported, current governance payment requiring a swap was established. No transaction was signed or sent by Payday.

## Governance outcomes

The [case files](../data/demo_cases) separate inputs available at the cutoff from later execution records. The planner can see only admissible evidence. We compare the frozen verdict to the later transfer **after** replay. A verified blocked report can describe an undetermined funding plan. This means evidence was insufficient to release a plan.

| Case and UTC cutoff | Decision using cutoff evidence | Held-out outcome |
| --- | --- | --- |
| [JIP-5](../data/demo_cases/jip5_bug_bounty_2024.json) · Aug 20, 2024 06:57 | Undetermined. The approved 1,000,000 JTO was visible. A token-only snapshot could not establish the 100,000-lamport fee allowance. | 1,000,000 JTO transferred 27 seconds later. |
| [JIP-8](../data/demo_cases/jip8_tiprouter_rent_2024.json) · Dec 1, 2024 22:40:40 | Undetermined. The proposal discussed unstaking 25,000 JitoSOL. Observed balances included 5.580575029 SOL and 42,647.301152208 JitoSOL. Approval, payee, executable historical liquidity and verified redemption terms were missing. | 25,000 SOL transferred on Dec 23. The transfer does not identify the funding path. |
| [JIP-20](../data/demo_cases/jip20_tiprouter_reimbursement_2025.json) · Aug 13, 2025 08:02 | Ready. Forum text mentioned 2,828 JitoSOL. The approved payload specified 2,827.801435757 native SOL and the observed SOL covered the payment and fees. | Exact asset and amount transferred 18 seconds later. |

All three eventually executed. The one positive matched, and two abstentions leave no basis to estimate performance on failed executions. No current quote filled a historical gap. See the [reviewed reports and elapsed times](verification.md#recorded-acceptance-cohort).

**[JIP-41](../data/demo_cases/jip41_subdao_strategy_2027.json)** was a contemporary investigation recorded Dec 11, 2026 at a 12:30 UTC cutoff. The three proposed USD budgets totalled $3.5 million with JitoSOL settlement. Approval, recipients and the USD fixing remained unresolved. The external vault showed 693,249.05 JTO against roughly 742,000 in the forum. Funding remained undetermined. There is no held-out execution label or claim about current status.

The [115-proposal Jito census and Pyth investigation](backend-hardening.md#documented-governance-obligation--partial) found no supported current swap obligation. The real Pyth conversion mandate exceeded both governance and asset scope. The agent escalated.

## Autonomous recovery and blocked payments

These are **hypothetical objectives** using real treasury observations and mainnet simulations. Each row uses its own capture and policy. A successful swap alone cannot verify the payment.

| Record | Observation | Decision |
| --- | --- | --- |
| [Dec 11 OpenAI recovery](../data/investigations/payment-5064ace610e44829a9bfdb83bfb3839b.json) | The SOL draft failed. The agent retired that route, read markets again and used 1.327418303 JitoSOL. At slot 480252120 it received 98.247004 USDC against a 97.776665 floor. | 4 + 98.247004 − 100 = 2.247004 USDC left after the simulated credit. 14 decisions in 32.922 s. This M5 run predates independent report review. |
| [Dec 11 restricted fees](../data/investigations/rent-68bdf435359f4c7bb38fe57408564bed.json) | Network fee 5,000 plus account rent 754,475 exceeded the 200,000-lamport budget. | Blocked despite sufficient swap proceeds. |
| [New 37.25 USDC objective](verification.md#recorded-acceptance-cohort) | A quote with inconsistent timing blocked the first run. A separate capture at slot 480277472 returned 34.167680 USDC from JTO. | Both reports passed review. The second simulated credit left 0.917680 USDC. |
| [Two-source settlement](../data/hardening/multiswap-reserves.json) | 312.593594396 JTO and 0.658705394 JitoSOL yielded 98.513969 USDC against a 98.017307 floor. | One atomic message credited 60 and 40 USDC at slot 480294699 using 302,857 compute units. This is a deterministic simulation fixture. |
| [Dec 13 NVIDIA runs](nvidia.md#live-investigations) | Lightning replanned after an unsupported SOL route and Ultra reviewed the reports. Two recoveries took 20.171 and 44.015 s. Two restricted runs took 21.735 and 20.421 s. | Two simulated 100 USDC credits and two verified blocks at 759,475 versus 300,000 lamports. [Earlier development failures](../data/nvidia/earlier-runs.json) are preserved separately. |

These selected examples cannot establish a reliability rate. Changing only the allowed share of CoinGecko volume from 0.1% to 0.001% switched a [recorded funding choice](funding-engine.md) from JitoSOL to SOL. Recomputing policy against a recording cannot renew a quote or predict execution.

## Verification benchmark

The same [frozen panel](../data/hardening/panel.json) contains ten valid canonical reports and thirty intentional mutations. Expected labels stayed outside reviewer inputs. Combined review requires both checks. Results come from the [Astra scores](../data/hardening/scores.jsonl) and [Ultra scores](../data/nvidia/scores.jsonl).

| Method | Valid accepted | Mutations rejected | False accepts | False rejects |
| --- | ---: | ---: | ---: | ---: |
| Deterministic | 10/10 | 30/30 | 0 | 0 |
| Astra alone | 10/10 | 19/30 | 11 | 0 |
| Ultra alone | 10/10 | 11/30 | 19 | 0 |
| Deterministic + Astra | 10/10 | 30/30 | 0 | 0 |
| Deterministic + Ultra | 10/10 | 30/30 | 0 | 0 |

On the held-out subset all methods accepted 3/3 controls. Astra caught 6/9 mutations, Ultra 3/9 and each combined method 9/9. Median review latency was 2.7425 s for Astra and 2.102 s for Ultra. Both missed citation substitutions. Neither contributed an additional detection on this panel. Canonical wording favors exact checks. These results do not measure free-form claims, upstream data integrity or general hallucination rates.

In a [separate revision trial](verification.md#verification-errors-and-revisions), six planted errors were rejected and one honest control passed. A clean JIP-5 report also suffered an initial false rejection in the seven-report cohort. That report and an intentionally corrupted JIP-20 draft each passed after one revision. The trials have different denominators.

## Reproduce offline

From a clean checkout with Python 3.12 and uv, install locked dependencies, then run the following in `backend/`. The assurance runner blocks outbound connections. The summaries read stored model decisions. They do not rerun inference.

```sh
uv sync --locked
uv run python scripts/offline_assurance.py
uv run python scripts/summarize_panel.py
uv run python scripts/summarize_panel.py --nvidia ../data/nvidia/scores.jsonl
uv run python scripts/multiswap_demo.py
uv run pytest -m "not live"
```

**Release scope.** The credential-free [recorded walkthrough](../README.md#judge-walkthrough) is suitable for review. Live production remains unapproved. NVIDIA pricing and service reliability are unverified, Render Free cannot supply the durable local spending ledger, and simulation confers no governance authorization or execution guarantee. No new provider calls were used for this report.

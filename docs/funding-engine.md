# Deterministic funding engine

`GET /api/cases/{case_id}/funding` evaluates the case at its stored cutoff with the default treasury policy. The Python tool `payday.funding.evaluate(inputs, mode, policy, *, markets=(), quotes=())` accepts validated M2 inputs and produces a frozen advisory `FundingPlan`. Its result includes the policy, per-obligation calculations and blockers, aggregate requirements, selected legs, payment shortfalls, separate fee or reserve gaps, rejected alternatives and evidence IDs. An unresolved USD fixing or redemption amount has no numeric requirement.

## Reproduce the live observation

From `backend`, run `uv run python -m payday.funding_demo` to evaluate the committed capture offline at its original observation time. The optional `--capture` flag makes fresh provider reads and saves `funding.json` in a new directory under `.payday/captures/`. It preserves the committed example. Both modes evaluate the same explicitly hypothetical 100 USDC obligation. The market, governance and payment evaluation code uses no LLM.

The December 11 capture observed the Jito treasury across finalized slots 480229877 and 480229878. Helius marks that inventory partial. It included 4 USDC, 12,245.570205814 SOL and 95,176.123886940 JitoSOL. Four Jupiter responses covered full and split quote sizes from two sources. They retain their exact response bodies, request parameters, route details and SHA-256 digests. The quote lifetime under the example policy was 120 seconds. [Recorded inputs](../data/funding/hypothetical-usdc.json)

| Hypothetical payment evaluated at 14:07:02 UTC | Existing USDC | Conversion inputs | Guaranteed total USDC | SOL fee budget |
| --- | ---: | --- | ---: | ---: |
| 100 USDC | 4 | 1.292560369 JitoSOL | 100.344999 | 0.0002 |
| 146 USDC using the same capture | 4 | 0.646280185 JitoSOL and 1.700263936 SOL through disjoint pools | 148.539355 | 0.0003 |

For the 100 USDC payment, Jupiter quoted 96.829144 USDC expected and 96.344999 USDC minimum at 50 bps slippage. The engine selected the covering single swap with the lower conservative USD input value. For the 146 USDC payment none of the individual captured routes covered the residual 142 USDC. The multi-source result uses each source balance and each pool once.

CoinGecko reported JitoSOL at $74.80 spot, a seven-day TWAP of approximately $78.361492, on-chain 24h volume of $2,486,022.81462045 and $2,759,507.4449 of total reserves in the selected observed pool. The conservative input valuation was $101.286959. Reducing the daily-volume share from 0.1% to 0.001% reduced admissible JitoSOL size to $24.860228. Applying the same reduction to the pool-reserve share independently capped it at $27.595074. Each policy selected the SOL route, with 96.369233 USDC minimum. Both comparisons reuse identical observations. Pool reserves screen trade size. The Jupiter route supplies executable liquidity evidence.

## Case results

| Case | Verdict | Evidence or binding constraint |
| --- | --- | --- |
| JIP-5 | undetermined | The slot-bounded JTO account covers 1,000,000 JTO. The partial inventory cannot verify the 100,000 lamport fee allowance. |
| JIP-8 | undetermined | Proposed 25,000 JitoSOL redemption. Missing payee and verified rate, fee and delivery timing. Historical executable DEX evidence is unavailable. |
| JIP-20 | ready | 3,102.565276948 SOL covers 2,827.801435757 SOL and the fee allowance. |
| JIP-41 | undetermined | Each of the three proposed USD budgets lacks approval, a payee address and a settlement pricing rule. |

## Tool boundaries

- The evaluator sizes each fixed token bill in exact base units and rounds buffered USD requirements up. A future settlement fixing remains unresolved. Redemption proceeds require matching source quantity, protocol state, verified fee, net proceeds and availability by the deadline.
- The engine allocates existing settlement assets before conversions. The combinations search evaluates at most 12 supplied quotes, prefers the smallest number of conversions that covers all obligations, then minimizes conservative source USD cost. It rejects shared AMM pools within a combination. `funding_market.funding_quotes` obtains bounded full, split and capacity-limited ExactIn alternatives for a residual payment.
- Limits apply across the portfolio. Spending caps include payments, conversion inputs and the SOL fee allowance. Sale-share caps use original holdings. USD reserves use conservative lower-bound valuations. The fee allowance is a configurable budget per payment and conversion. Actual network fees, account creation, authority, transaction simulation and settlement require subsequent verification.
- Historical evaluation accepts only case inputs. The recorded live example is reproducible at its capture time. Fresh reads are necessary for a current verdict. Supported market and asset identities follow the M2 allow-list.
- Positive coverage can use a verified subset of holdings. Missing evidence in a partial inventory cannot establish whole-treasury insolvency. A failed bounded search describes the alternatives considered. It cannot establish global market illiquidity.

# Verified API capabilities

Verified live on 2026-12-11 (12:21Z) by `backend/scripts/verify_apis.py`; redacted output in
`docs/evidence/api-verification.json`. All calls are read-only.

| Provider | Capability | Result |
| --- | --- | --- |
| OpenAI | `OPENAI_MODEL` (`gpt-6.2-sol`) listed and answers via Responses API | pass |
| OpenAI | `OPENAI_VERIFIER_MODEL` (`gpt-6.2-astra`) listed and answers | pass |
| OpenAI | Strict JSON-schema structured output on primary model | pass |
| CoinGecko Pro | `/key`: 500 req/min, 500k monthly credits | pass |
| CoinGecko Pro | `/simple/price` JTO, SOL, JitoSOL, USDC | pass |
| CoinGecko Pro | On-chain token price by Solana mint (GeckoTerminal) | pass |
| CoinGecko Pro | Historical snapshot (JTO on 2024-08-20: $2.365) | pass |
| CoinGecko Pro | `market_chart/range` hourly, 7 days before JIP-5 execution (168 points, enables 7-day TWAP) | pass |
| Helius | RPC `getHealth`, `getSlot`, `getBalance`, `getTokenAccountsByOwner`, `getProgramAccounts`, `getTransaction` | pass |
| Helius | DAS `getAsset` (JitoSOL) | pass |
| Helius | Enhanced Transactions by address | pass |
| Jupiter | `lite-api.jup.ag/swap/v1/quote` (100k JTO→USDC: 14,628.03 USDC, impact 0.0294, 4 hops) | pass, no key |
| Jupiter | `lite-api.jup.ag/price/v3` | pass, no key |
| Jupiter | `api.jup.ag/swap/v1/quote` without `x-api-key` | HTTP 200 at test time |

Notes:

- Funding coverage must use Jupiter's `otherAmountThreshold` (guaranteed minimum output), not
  `outAmount`; the contracts enforce this.
- Jupiter `priceImpactPct` is a fraction: 0.0294 matches the ~2.9% gap between the quote and
  100k × $0.1507 reference.
- CoinGecko aggregate and on-chain JitoSOL prices differed by 0.41% at the same moment; Payday
  must record which source and rule priced each obligation.
- Jupiter's keyless hosts may be rate-limited or deprecated; M2 adds backoff and a recorded-response
  fallback for tests.

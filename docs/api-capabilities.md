# Verified API capabilities

Verified live on 2026-12-11 (12:21Z) by `backend/scripts/verify_apis.py`; redacted output in
[`docs/evidence/api-verification.json`](evidence/api-verification.json). These checks establish capability at capture time. Repeating the script consumes provider quota including paid OpenAI calls and writes a new file under `.payday/captures/`. [NVIDIA was evaluated separately on December 13](nvidia.md).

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
- Offline tests use recorded responses. Production reads surface provider failures.

## M2 evidence API

All operations below use GET under `/api/evidence`. Provider-backed routes require [deployment authorization](backend-hardening.md#judge-access-in-the-product-ui), including historical reads that fetch data. Recorded replays require no credentials. FastAPI serves the parameter and response schemas at `/docs`. Python callers can use the same functions in `payday.integrations.treasury`, `market` and `governance` with a `Providers` instance.

| Path | Inputs and result |
| --- | --- |
| `/live/treasuries/{owner}` | Finalized native SOL, SPL and Token-2022 accounts, allow-listed totals, excluded accounts and context slots. |
| `/archive/treasuries/{owner}` | Required `slot` and optional repeated `token_account`. Returns the last indexed post-balances through the end of that slot. |
| `/live/markets/{symbol}` | CoinGecko aggregate and on-chain USD prices and rolling 24h volume, Jupiter v3 USD price and signed deviations from both CoinGecko observations in basis points. |
| `/archive/markets/{symbol}` | Required timezone-aware `as_of`. Hourly price observations, rolling 24h USD volumes and a seven-day time-weighted USD price. |
| `/live/quote` | `input_symbol`, `output_symbol`, integer `raw`, `slippage_bps`, optional `max_age_seconds` (default 60). Returns typed ExactIn DEX terms, route steps, fee fields when supplied, freshness and the full quote capture. |
| `/archive/quote` | Pair, raw input amount, slippage and a timezone-aware `as_of`. Returns `status: unavailable` and `reason: no_historical_quote_source`. The request makes zero provider calls. |
| `/live/proposals/{proposal}` | Current Jito ProposalV2 and linked ProposalTransactionV2 payload accounts. Each read carries its own context slot. |
| `/archive/proposals/{proposal}/payloads/{address}` | Required `slot`. Decodes the immutable insertion when it is the latest successful touch of the payload at cutoff. |
| `/archive/proposals/{proposal}/payloads/{address}/reconciliation` | `slot`, Discourse `post` and `revision`. Verifies the original post belongs to the topic referenced at proposal creation, compares literal asset and amount mentions with transfer instructions and flags ambiguity for review. |
| `/evaluation/proposals/{proposal}/executions/{signature}` | Required upper-bound `slot`. Returns transfers under the successful governance execution and marks the evidence for evaluation. |

### Supported scope

Governance decoding targets the Jito DAO's SPL Governance deployment on Solana mainnet at
`jtogvBNH3WBSWDYD5FJfQP2ZxNTuf82zL8GkEhPeaJx`, including ProposalV2, linked ProposalTransactionV2
payloads and Jito forum reconciliation. Governance routes accept a `program` query parameter
that defaults to this deployment. An unsupported program selection or a live proposal account
owned by another program returns HTTP 422 with `detail.code = unsupported_governance_program`.
Historical reads require a matching Jito instruction in the slot-bounded archive.

Market and liquidity reads accept these six case-sensitive symbols.

| Symbol | Program | Mint | Decimals |
| --- | --- | --- | --- |
| SOL | Native | — | 9 |
| wSOL | SPL Token | `So11111111111111111111111111111111111111112` | 9 |
| JitoSOL | SPL Token | `J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn` | 9 |
| JTO | SPL Token | `jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL` | 9 |
| USDC | SPL Token | `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v` | 6 |
| PYUSD | Token-2022 | `2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo` | 6 |

Unknown symbols return HTTP 422 with `detail.code = unsupported_asset`. Both scope errors
include `detail.requested` and `detail.supported`. Python tools raise the corresponding
`UnsupportedAssetError` or `UnsupportedGovernanceProgramError`. Treasury inventory uses mint,
program and decimals to verify token identity, reports frozen or unrecognized accounts in its
exclusions, and labels mixed-slot results or opaque balances partial. SOL and wSOL stay distinct
in inventory.

### Conversion evidence

`StakingRedemption` records a stake pool, a gross rate, exact gross and net proceeds, the protocol
fee and when the output becomes spendable. The rate, fee and settlement timing each cite
point-in-time on-chain evidence. The contract represents protocol redemption terms for callers
that have those observations. JIP-8 has an empty `staking_redemptions` list at its replay cutoff.

`DexSwapQuote` records expected and minimum conversion rates after the quoted route, venue fees
when reported and settlement within a successful swap transaction. Network and prioritization
fees require separate evidence. `capture.response_json` carries the full original UTF-8 response
body, including unmodeled fields. `capture.request` records the endpoint and every query parameter.
`request_sha256` hashes the UTF-8 string `GET <full URL>` and `response_sha256` hashes the
UTF-8 response body. The capture records receipt time, and the quote records block time at its
context slot. `QuoteRead` checks the digests, the evidence link and the typed projection on
validation. These checks verify consistency of the captured data. Later unsigned construction can
use the complete provider response as `quoteResponse`. [Jupiter quote schema](https://developers.jup.ag/docs/api-reference/swap/v1/quote) · [Jupiter quoteResponse field](https://developers.jup.ag/docs/api-reference/swap/v1/swap-instructions)

The historical market window integrates the last known price over elapsed milliseconds. It requests a leading sample for the opening boundary, discards observations beyond the cutoff and rejects price gaps over 90 minutes. Each reported volume is a rolling 24-hour observation. Provider archives can incorporate revisions after the original observation. These indicative prices support valuation. Historical execution remains unknown where route evidence is unavailable. [CoinGecko range data](https://docs.coingecko.com/reference/coins-id-market-chart-range)

Jupiter quote age is measured from the context slot's block time and must be nonnegative. Recheck freshness when consuming a quote. The threshold expresses the minimum output conditional on successful execution. Live routes reject historical query parameters. Missing archive rows, unsupported payload touches and exhausted transient retries surface as errors. Reads try at most three times and honor short Retry-After delays. Longer cooldowns return control to the caller.

The mainnet recordings in `backend/tests/fixtures/m2/` retain the request path or RPC arguments and response body. Forum fixtures retain only identity, timestamps and the excerpts used by the tests. Live integration tests repeat these operations against the providers. Use `PAYDAY_LIVE_TESTS=1 uv run pytest -m live` from `backend/`.

### Recorded measurements

| Observation | Measured result |
| --- | --- |
| Jito treasury on December 11, 2026 | Seven included accounts, 53 exclusions. Native and token reads landed at slots 480,218,107 and 480,218,108, so the inventory is partial. Two accounts held a combined 95,176.123886940 JitoSOL. |
| JTO spot cross-check | Aggregate $0.151879, on-chain $0.1518700 rounded, Jupiter $0.1513124 rounded. Jupiter was 37.30 bps below the aggregate. CoinGecko reported $23,986,553.427060686 of rolling 24h volume. |
| SOL to USDC at 13:24:42 UTC on December 11, 2026 | Jupiter quoted 57.305685 USDC for 1 SOL, with a 57.019157 USDC floor at 50 bps slippage, one route step, reported impact 0 and context slot 480,218,112. |
| JitoSOL archive ending at the JIP-8 cutoff | Seven-day TWAP $276.7686485873 rounded, using 169 price observations including the opening anchor and 168 rolling volume observations. |

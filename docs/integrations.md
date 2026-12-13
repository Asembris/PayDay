# CoinGecko and Solana in detail

The README summarizes what each integration contributes. This page lists every call, where it is made and which decision it changes. All provider reads happen in the backend. The browser never sees a key.

## CoinGecko API

Base URL `https://pro-api.coingecko.com/api/v3`, authenticated with the `x-cg-pro-api-key` header ([`config.py`](../backend/src/payday/config.py)). Price and market data powered by [CoinGecko API](https://www.coingecko.com/en/api/).

| Endpoint | Code | What Payday does with it |
| --- | --- | --- |
| `/simple/price` with `include_24hr_vol` and `include_last_updated_at` | [`integrations/market.py`](../backend/src/payday/integrations/market.py) `spot` | Aggregate USD price and rolling 24h volume. `last_updated_at` becomes the observation time, which the policy's `max_observation_age_seconds` (default 900) checks. Values the treasury in the overview. |
| `/onchain/simple/networks/solana/token_price/{mint}` | `spot` | A second, on-chain USD price for the same verified mint, plus on-chain 24h volume. |
| `/coins/{id}/market_chart/range` (hourly, seven days before the cutoff) | `historical_market` | Seven-day time-weighted price and hourly volumes. The window is validated against the cutoff so a replay cannot see the future. |
| `/onchain/networks/solana/tokens/{mint}/pools` | [`funding_market.py`](../backend/src/payday/funding_market.py) `capture_market` | Largest observed pool's `reserve_in_usd` for the verified mint. |
| `/simple/price` for the counter-asset | `spot(quote_valuation=True)` | Timestamped USD mark used to turn a one-token Jupiter probe into a quote-implied USD price. |
| `/key` and `/coins/{id}/history` | [`scripts/verify_apis.py`](../backend/scripts/verify_apis.py) | Optional, metered verification of plan limits and historical snapshots ([recorded result](api-capabilities.md)). |

### Decisions that change because of CoinGecko

[`FundingMarket`](../backend/src/payday/funding_market.py) combines these reads into three guards before any swap is admitted:

1. **Conservative price band.** `low` and `high` are the minimum and maximum of the aggregate price, the on-chain price, the seven-day TWAP and Jupiter's price. Swap inputs are sized at the pessimistic edge of that band and rounded up.
2. **Deviation limit.** If `high > low × (1 + max_market_deviation)` (10% by default) the market is refused as inconsistent.
3. **Sale capacity.** A conversion may not exceed `min(aggregate 24h volume, on-chain 24h volume) × max_daily_volume_share` or `pool reserve × max_pool_reserve_share` (0.1% each by default).

The [funding engine record](funding-engine.md) shows these guards changing the route. With the December 11 capture, JitoSOL was quoted at $74.80 spot against a seven-day TWAP near $78.36. Lowering the volume share from 0.1% to 0.001% cut admissible JitoSOL to $24.86, and the same cut on pool reserves capped it at $27.60. Both policies then selected the SOL route instead. Jupiter supplies executable liquidity; CoinGecko decides how much of it the treasury is allowed to use.

## Solana

Reads go through Helius mainnet RPC ([`integrations/provider.py`](../backend/src/payday/integrations/provider.py)). Nothing in the codebase can send a transaction: [`test_no_signing.py`](../backend/tests/test_no_signing.py) fails the build if a signing or broadcast call, keypair or seed phrase appears in backend or frontend source, and the draft contracts fix `signed` and `broadcast` to `Literal[False]`.

| Method | Use |
| --- | --- |
| `getTokenAccountsByOwner`, `getBalance`, `getMultipleAccounts` | Finalized treasury inventory across native SOL, SPL Token and Token-2022, with context slots and an allow-list. |
| `getTransactionsForAddress`, `getTransaction`, `getBlockTime` | Slot-bounded account history, so historical replays see only balances that existed at the cutoff. |
| `getProgramAccounts`, `getAccountInfo` | SPL Governance `ProposalV2` and `ProposalTransactionV2` decoding for the Jito DAO program `jtogvBNH3WBSWDYD5FJfQP2ZxNTuf82zL8GkEhPeaJx`; a finalized census of 115 proposals. |
| `getLatestBlockhash`, `getMinimumBalanceForRentExemption` | Unsigned v0 message assembly and exact rent accounting for recipient token accounts. |
| `simulateTransaction` with `sigVerify: false`, `replaceRecentBlockhash: true` and a minimum context slot | Runs the unsigned funding and payment message against mainnet state. Payday reconciles pre/post SOL and token balances, minimum swap output, fees and rent at the bank slot. |

Beyond RPC, Payday compiles versioned messages with verified address lookup tables, Jupiter `swap-instructions`, idempotent associated token account creation and `TransferChecked` ([`transaction_tools.py`](../backend/src/payday/transaction_tools.py)). It rederives the Jito governance and native treasury PDAs from finalized account bytes and exports only directly funded fixed transfers in SPL Governance `InstructionData` format ([governance preparation](backend-hardening.md#governance-preparation--pass-within-supported-scope)).

### Why simulation matters

A funding plan can look correct on paper and still fail on chain: the recipient needs a token account, rent comes out of the fee payer, and a swap's real output differs from its quote. Solana's `simulateTransaction` lets Payday measure all of that without a key. The recorded fee-limited run shows the point. The swap simulated successfully, but the atomic message needed 759,475 lamports for fee and account creation against a 200,000-lamport allowance, so Payday returned `fee_budget` and withheld verification ([transaction simulation](transaction-simulation.md)).

A simulation is evidence about one message at one slot. It confers no governance authority and is not an execution.

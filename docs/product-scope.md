# Product scope

## Problem

DAO treasuries approve payments in governance, often denominated in USD but settled in volatile
tokens, and frequently without checking whether the treasury holds the settlement asset, at what
price it will be converted, or whether the market can absorb the required swap. Discrepancies
between proposal text and executed payloads can change the required asset (see JIP-20).

## Users

- DAO delegates and treasury stewards evaluating a proposal before voting.
- Multisig signers checking an approved payment before execution.
- Hackathon judges reproducing the analysis from primary sources.

## In scope

- Obligation lifecycle from evidence: hypothetical, proposed, approved, executed, rejected.
- Slot-pinned treasury snapshots on Solana (native SOL, SPL Token, Token-2022).
- USD and token denominated obligations, with explicit pricing rules.
- Market prices (CoinGecko, cross-checked with Jupiter) and executable liquidity (Jupiter quotes).
- Policy checks: price impact, slippage, max share of a holding sold, reserves, quote freshness.
- Readiness verdicts: ready, ready_with_swap, ready_with_redemption (planning only), at_risk, insufficient, undetermined.
- An adaptive agent that investigates gaps, selects tools, plans funding, verifies its own claims
  and revises within fixed bounds.
- Unsigned transaction construction and safe simulation of funding legs and payments (M4).
- Evidence trail for every number; historical replays with ground truth held out of inputs.
- Historical replay (as of a past slot) and live assessment.

## Out of scope

- Custody of signing keys, signing any transaction or message, or broadcasting / submitting
  transactions or bundles. Simulation of unsigned drafts is in scope; execution is not.
- Investment advice, price predictions, or recommendations to buy or sell.
- Chains other than Solana; non-Jito DAOs until the core is proven (the contracts are DAO-agnostic).
- Tax, accounting or legal opinions.

## Claims policy

Payday states only what its evidence supports. Indicative USD figures are labelled with source and
observation time. Proposed obligations are never presented as approved.

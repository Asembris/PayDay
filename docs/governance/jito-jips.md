# Jito DAO governance research: JIP-5, JIP-20, JIP-41

Researched 2026-12-11. Status comes from **on-chain** SPL Governance accounts of the Jito
governance program `jtogvBNH3WBSWDYD5FJfQP2ZxNTuf82zL8GkEhPeaJx` (decoded by
`backend/src/payday/integrations/spl_governance.py`; full snapshot of 115 proposals at slot
480,200,828 in `docs/evidence/jito-onchain-proposals.json`). Forum text establishes intent only.

## Status vocabulary

| Term | Meaning in Payday |
| --- | --- |
| Historical | An executed obligation replayed as of a moment before execution. |
| Proposed | Published proposal with no successful on-chain vote. |
| Approved | On-chain proposal `Succeeded` (or `Completed`) but the payment not executed. |
| Executed | Payment instruction executed on-chain; cites the transaction. |
| Hypothetical | Constructed scenario with no governance artefact. Never mixed with the above. |

## Summary

| JIP | Obligation | On-chain status | Executed payload | Payday status |
| --- | --- | --- | --- | --- |
| JIP-5 | 1,000,000 JTO to bug-bounty multisig | `Completed`: Approve 10,640,114 JTO, deny 752; vote 2024-08-14→19 | SPL transfer 1,000,000 JTO, 2024-08-20 06:57:27Z, tx `5kg76x…HaGz` | Executed (historical) |
| JIP-20 | Reimburse Jito Labs ~2,828 SOL | `Completed`: Approve 12,779,516 JTO, deny 0; vote 2025-08-05→12 | System transfer 2,827.801435757 SOL, 2025-08-13 08:02:18Z, tx `4PKKZc…YAm` | Executed (historical) |
| JIP-41 | $1M + $1.5M + $1M in JitoSOL to three subDAOs | **No on-chain proposal** (latest on-chain JIP is JIP-39) | none | Proposed |

## JIP-5: Bug Bounty Program

- Forum: <https://forum.jito.network/t/jip-5-bug-bounty-program/340> (2024-07-12). 1M JTO to a
  3-of-5 multisig (3 Jito Foundation, 2 Asymmetric Research). Bounties are USD-denominated, paid in
  JTO at a 7-day TWAP at settlement; critical up to $250k; Immunefi fee 10% of payouts; unspent
  funds return after 24 months.
- On-chain proposal `4EGs4zsLDYNSyDyKVTTBQN4gHbNvBFPLQEQ2mBMdmkG9`: Completed, 1/1 transactions.
- Execution `5kg76x867BMcPwvCZLCfSGCDhruxzFperAAko9AX4Yq7NSVBKB1CBAZ9fQ7a4BfPv4dnG9ZYYrScrBBAESx3HaGz`
  (slot 284,702,012): treasury JTO account `2Ch9AW…` 233,357,148 → 232,357,148 JTO; recipient
  token account `8efsnN…` (owner `6gPfHG…`).
- After execution: on 2025-01-07 the balance moved to token account `9FhhAP1G…` (owner
  `GX9tT4x7…`), which holds **693,249.05 JTO** at slot 480,199,510. A forum update (2025-05-12)
  reports one payout of 8,353.52 JTO.

## JIP-20: Resolution of Transitionary TipRouter Payments

- Forum: <https://forum.jito.network/t/jip-20-resolution-of-transitionary-tiprouter-payments/837>
  (2025-07-18). Jito Labs paid 35 validators 2,828 SOL after a merkle-root discrepancy in one epoch;
  the JIP reimburses Jito Labs from the DAO treasury.
- **Text inconsistency:** the Specification says "2828 SOL"; Outcomes and Cost Summary say
  "2828 JitoSOL".
- On-chain proposal `9jxZW8LxApcqxkFvd8bGUbPyCD8faUptCc3oFqWrFtrh`: Completed, 1/1 transactions.
- Execution `4PKKZcYooRebEoxiK6T17oB2Q99pbHBMsduCUtCNJYPecsRV9bR36tHXba9af1PHQmG5eZEAgeHkbPofDeywKYAm`
  (slot 359,739,428): a **native SOL** System Program transfer of 2,827,801,435,757 lamports from the
  treasury `5eosrve…` (3,102.565 → 274.764 SOL, i.e. 91.1% of its native SOL) to `BuxGAw2…`.
  The chain resolves the text ambiguity: settlement asset was SOL.

## JIP-41: Accelerate Jito: 2027 subDAO Strategy

- Forum: <https://forum.jito.network/t/jip-41-accelerate-jito-2027-subdao-strategy/1154>
  (2026-11-23), "Status: OFFICIAL" (moderator-approved draft), published alongside JIP-40, 42, 43.
- Proposed obligations, each "funded at vote approval from the DAO treasury" in JitoSOL to a
  subDAO multisig, 12-month terms, unspent funds returned:
  - Compute subDAO: $1M (25% earmarked to support Security).
  - Security subDAO: $1.5M (bounty plus signing-hardware refresh and audits).
  - Community subDAO Season 3: $1M.
- Also proposes returning "around 742k JTO" of outstanding bounty funds to the treasury. On-chain
  the bounty vault holds 693,249.05 JTO (difference ~48.8k JTO, unexplained in public sources).
- **Governance status:** no `ProposalV2` account for JIP-40 to JIP-43 exists in the Jito governance
  program at slot 480,200,828. JIP-41 is **proposed, not approved, not executed**.
- Open questions Payday flags: USD→JitoSOL pricing rule is unspecified; subDAO multisig addresses
  are unpublished (the JIP itself notes a prior multisig was recorded as 4-of-10 where its JIP said
  4-of-6); budget totals are in embedded images not machine-readable.
- Indicative only (CoinGecko on-chain JitoSOL $75.229 at 2026-12-11T12:21Z): $3.5M ≈ 46,525
  JitoSOL against 95,176.12 JitoSOL held by the treasury (≈48.9%). CoinGecko aggregate showed $75.54
  at the same time, a 0.41% spread that changes the JitoSOL owed; this is why the pricing rule
  matters.

## Related observations

- JIP-36, 37, 38, 39 are `Succeeded` with zero transactions (signalling votes); "approved" does not
  imply any payload will execute.
- Several on-chain proposals were cancelled and resubmitted (e.g. JIP-21, JIP-25, JIP-32); Payday
  must key obligations by the completed proposal, not the first match by name.

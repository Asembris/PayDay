# Demo cases

All cases live in `data/demo_cases/*.json`, validate against `DemoCase`, and are served by the API.

## Structure: inputs vs ground truth

Each case has two strictly separated parts:

- **`inputs`**: only facts observable at `inputs.as_of`. This is the only part the agent graph
  receives (`run_audit(case.inputs)`). Validators reject any input evidence with
  `observed_at > as_of` and any obligation marked executed after `as_of`.
- **`ground_truth`** (replays only): what happened afterwards (execution time, signature, settled
  asset and amount, findings). Used for evaluation; never enters agent state. Live cases cannot
  have ground truth.

For the JIP-5 and JIP-20 replays, obligations are `approved` (the vote had concluded), and their amounts come from the
on-chain **proposal payload accounts**, which existed before voting. Execution transactions appear
only in ground truth.

## Holdings completeness

| Label | Meaning |
| --- | --- |
| `complete` | Every balance of the owner at the slot. |
| `filtered` | Every balance observed; some excluded by a stated rule (e.g. unverified airdrops). |
| `partial` | Only some balances reconstructed. Not valid for whole-treasury conclusions. |

Non-complete snapshots must carry an `excluded_note`.

## Cases

| Case | Mode | `as_of` | Holdings | What it demonstrates |
| --- | --- | --- | --- | --- |
| `jip5-bug-bounty-2024` | replay | 2024-08-20 06:57:00Z | **partial** (JTO only) | Token-denominated obligation in the DAO's own token. |
| `jip8-tiprouter-rent-2024` | replay | 2024-12-01 22:40:40Z | **partial** (native SOL and one JitoSOL account) | Proposed rent funding denominated in JitoSOL with native SOL settlement. |
| `jip20-tiprouter-reimbursement-2025` | replay | 2025-08-13 08:02:00Z | **partial** (SOL only) | Text names SOL and JitoSOL; the pre-vote payload fixes native SOL. |
| `jip41-subdao-strategy-2027` | recorded contemporary investigation (`live` at capture) | 2026-12-11 12:30:00Z | filtered | USD-denominated, JitoSOL-settled, proposed-only obligations with unknown payees and pricing rule. |

Replay balances are valid at `as_of`: the JTO account last changed on 2024-06-15 (slot
272,021,463) and the SOL treasury at 2025-08-13 08:01:47Z (slot 359,739,350), both before `as_of`
and with no change until execution.

## JIP-8 keeper rent

Revision 4 specified unstaking 25,000 JitoSOL to fund rent in native SOL. It cited an October rent requirement of 17,800 SOL. The proposal was still at the discussion stage on December 1. The forum's current first post incorporates a December 17 edit, so replay ingestion requests the numbered revision explicitly. [December 1 text](https://forum.jito.network/posts/799/revisions/4.json)

At slot 304,829,931 the paying address held **5.580575029 SOL**. One verified account under the same authority held **42,647.301152208 JitoSOL**. Meeting the proposed terms required obtaining native SOL. The exact redemption proceeds, achievable route and costs were unknown at the cutoff. The token observation comes from a failed transaction whose finalized metadata still records the account's post-balance. [Native balance](https://solscan.io/tx/2oZBkL5qzmFBcbcpuk9suh7g5HEtSsQhL9tNToUxn9JP2onv8z9qKn98UVJa8dZJDff5TqL7Jna1bnAWa5ESzva8) · [JitoSOL balance](https://solscan.io/tx/4bnozNKUSzSBXsEX2QMH59NyeBfosE4D4Zj3YYtXJP4HThMzSnsY46fXVfxecbZYoFHFEDzFqR6fQHwy32VifPfQ)

The audit returns `undetermined` with `redemption_terms_unavailable` and
`historical_quote_unavailable`. Protocol redemption needs evidence of the rate, fee and
spendable settlement timing. The historical quote request records that executable DEX
liquidity is unknown at the cutoff.

**Held-out evaluation.** On December 23 the governance execution transferred exactly **25,000 SOL** from the same treasury. Its CPI identifies the payer, recipient and lamports. The execution alone does not establish how the treasury sourced that SOL. [Governance execution](https://solscan.io/tx/3ngnHHedTWW7dC9pJYn3ySsEV5h3UckTzesNPbxSMX1PFsLm1decHizVFBrGQr1S54aMp7UCFPLs5zxJA819APN1)

From `backend/`, run `uv run python scripts/rebuild_tiprouter.py` to re-fetch the case and compare every field except retrieval timestamps. The recorded tests run the same readers with distinct input and evaluation fixtures. The input-only API is `GET /api/cases/jip8-tiprouter-rent-2024/inputs`.

## Reproducing

For offline checks, run `uv run pytest tests/test_cases.py` from `backend/`. The following are optional fresh provider reads. Capture scripts use a new directory under `.payday/captures/` and leave published evidence intact.

- Governance: `uv run python scripts/capture_governance.py` ([original snapshot](evidence/jito-onchain-proposals.json)).
- Balances: `getSignaturesForAddress` / `getTransaction` on the cited accounts and slots, or
  `getBalance` / `getTokenAccountsByOwner` on `5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF` (live).
- The [API probe](api-capabilities.md) includes billable OpenAI calls. Use its recorded results for offline evaluation.

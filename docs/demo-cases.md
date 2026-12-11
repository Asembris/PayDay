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

For replays, obligations are `approved` (the vote had concluded), and their amounts come from the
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
| `jip20-tiprouter-reimbursement-2025` | replay | 2025-08-13 08:02:00Z | **partial** (SOL only) | Text names SOL and JitoSOL; the pre-vote payload fixes native SOL. |
| `jip41-subdao-strategy-2027` | live | 2026-12-11 12:30:00Z | filtered | USD-denominated, JitoSOL-settled, proposed-only obligations with unknown payees and pricing rule. |

Replay balances are valid at `as_of`: the JTO account last changed on 2024-06-15 (slot
272,021,463) and the SOL treasury at 2025-08-13 08:01:47Z (slot 359,739,350), both before `as_of`
and with no change until execution.

## Gap to close in M2: a real obligation that needs funding planning

None of the M1 cases exercises the funding engine meaningfully:

- JIP-5 is paid in JTO from a treasury holding ~233× the amount.
- JIP-20 is paid in SOL already held (large share, but no conversion).
- JIP-41 is settled in JitoSOL, which the treasury already holds roughly twice over, and it is
  not approved.

M2 must add at least one **real, evidence-backed obligation whose settlement asset is not held
in sufficient quantity**, so that readiness depends on swaps (guaranteed minimum output, price
impact, share-of-holding caps), aggregation with other obligations, reserves and quote freshness.
Candidates should be found in M2 among executed or approved DAO payments settled in a stablecoin
or another asset the paying treasury held too little of; if no historical case qualifies, any
constructed scenario must be labelled `hypothetical` and kept separate from real cases.

## Reproducing

- Governance: `uv run python scripts/capture_governance.py` (snapshot in
  `docs/evidence/jito-onchain-proposals.json`).
- Balances: `getSignaturesForAddress` / `getTransaction` on the cited accounts and slots, or
  `getBalance` / `getTokenAccountsByOwner` on `5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF` (live).
- Market data: `uv run python scripts/verify_apis.py`.

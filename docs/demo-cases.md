# Demo cases

All cases live in `data/demo_cases/*.json`, validate against `DemoCase`, and are loaded by the API.
Every obligation and holding cites evidence ids that must resolve within the case (enforced).

| Case | Mode | As of | What it demonstrates |
| --- | --- | --- | --- |
| `jip5-bug-bounty-2024` | replay | 2024-08-20 06:57Z (slot 284,702,012) | Token-denominated obligation in the DAO's own token; trivially ready (0.43% of JTO). |
| `jip20-tiprouter-reimbursement-2025` | replay | 2025-08-13 08:02Z (slot 359,739,428) | Text-vs-chain settlement asset conflict; payment consumed 91.1% of native SOL. |
| `jip41-subdao-strategy-2027` | live | 2026-12-11 12:18Z (slot 480,199,510) | USD-denominated, JitoSOL-settled, proposed-only obligations with unknown payees and pricing rule. |

## Reproducing

- Holdings and pre-balances: `getTransaction` on the execution signatures (replays) or
  `getBalance` / `getTokenAccountsByOwner` on `5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF` (live).
- Governance status: `uv run python scripts/capture_governance.py`.
- Market data: `uv run python scripts/verify_apis.py`.

## Deliberate limits

- Replays reconstruct only balances evidenced by the execution transaction; other assets at that
  slot are not invented (`excluded_note`).
- The live treasury holds ~45 other token balances, mostly unsolicited airdrops; they are excluded
  until verified and never counted as funding sources.
- No hypothetical case is included in M1; hypotheticals will be clearly labelled when added.

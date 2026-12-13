# M6.5 backend hardening

Measurements were taken on Solana mainnet on December 11, 2026. The two Jito payment portfolios below are explicitly hypothetical. All transaction messages had empty signature slots. All financial effects are bank simulation observations.

## Atomic funding and settlement · PASS

At slot **480294699**, one 1,139-byte v0 message consumed 302,857 compute units. The simulated Jito treasury started with 4 USDC. Its policy reserved 1 USDC and 1 SOL, capped sales at 420 JTO and 0.85 JitoSOL, and allowed up to 50 bps slippage per swap.

| Source debit | Individual minimum USDC | Simulated USDC |
| --- | ---: | ---: |
| 312.593594396 JTO | 49.046381 | 49.296958 |
| 0.658705394 JitoSOL | 48.970926 | 49.217011 |
| Total | 98.017307 | 98.513969 |

The two recipient accounts gained exactly 60 and 40 USDC. The closing treasury balance was **2.513969 USDC**. The system-account debit reconciled to 5,000 lamports in network fees and 1,508,950 lamports for two new associated token accounts. Each full-size single-source alternative exceeded its spending cap. The planner also rejected candidates on route overlap and cumulative volume/pool limits. An earlier atomic run at slot 480292156 produced 98.626551 USDC against a 98.119761 minimum. [Portfolio with reserves](../data/hardening/multiswap-reserves.json) · [First atomic receipt](../data/hardening/multiswap.json)

The first market capture failed the observation-age policy. For the successful captures the demo explicitly requested quote-implied USD valuations. Each uses a separate one-token Jupiter ExactIn probe, its bank timestamp and a timestamped CoinGecko USD mark for the counter-asset. The probe, USD basis and request/response digests are recorded. The executable funding quotes are separate reads. CoinGecko aggregate and on-chain prices, seven-day TWAP, volume and pool capacity still enter the funding checks. The normal spot tool continues to expose Jupiter Price V3. [Rejected capture and funding assessment](../data/hardening/multiswap-blocked.json)

Preparation accepts up to four distinct classic SPL swap inputs and eight fixed payments in one settlement asset. Reconciliation checks per-route CPI token movements, cumulative treasury debits, beneficiary credits, fees, rent and reserves. If a multi-swap portfolio cannot fit, individually encodable swap messages can produce `independent_swap_diagnostics`. These cannot establish sequential settlement. The final payment verdict requires an atomic payment receipt.

From `backend/`, replay both successful captures with `uv run python scripts/multiswap_demo.py`. Use `--capture` for a fresh read and simulation written to a new directory under `.payday/captures/`. An explicit `--output` requires a new file. Fresh runs can return a blocker.

## Documented governance obligation · PARTIAL

A finalized Jito census covered 115 ProposalV2 accounts at slot 480284811. Three succeeded proposals had outstanding instructions. Their payloads concerned council membership or metadata. The search did not establish a current Jito payment requiring a swap. [Proposal census and decoded candidates](../data/hardening/proposal-census.json)

The Pyth DAO provides a genuine ongoing conversion and delivery obligation. OP-PIP-136 requires the Council Ops multisig to convert eligible revenue into PYTH and return all purchased PYTH to the DAO treasury. Terms include a 5% slippage ceiling, a $25,000 transaction cap, a 0.1% minimum limit-order discount and public proofs. The December 3 distribution delivered 734,980 USDC into the mandate. Its settlement quantity depends on purchases. A fixed PYTH amount or delivery deadline for this tranche was not established. [Approved mandate](https://forum.pyth.network/t/passed-op-pip-136-pyth-strategic-reserve-v2/2711) · [Council transfer proposal](https://forum.pyth.network/t/passed-op-pip-146-transfer-non-pyth-dao-treasury-balance-to-the-pythian-council-ops-multisig-for-pyth-purchases/2774) · [December distribution](https://forum.pyth.network/t/pyth-pro-douro-labs-report-november-2026/2779)

The finalized proposal accounts for 136 and 146 both decoded to Completed. The beneficiary is `Gx4MBPb1vqZLJajZmsKLg8fGw9ErhoKsR8LeKcCKFyak`. The Ops wallet is `GAdn7TZhszf5KTfwNRx3A2nP6KCRFEWucZubgdEqbJA2`. The previous delivery closed the observed Ops PYTH account at zero. The bounded subsequent account history contains 572 successful transactions, including 571 credits and zero debits, through slot 480285602. Its closing balance was 7,562,054.924088 PYTH. Attribution of this entire balance to the December distribution remains unverified. [Primary account and transfer evidence](../data/hardening/pyth-mandate.json) · [Paginated account history and signatures](../data/hardening/pyth-council-flows.json) · [Prior delivery report](https://forum.pyth.network/t/pyth-strategic-reserve-november-2026-report/2772)

The live agent requested governance evidence and escalated on the Pyth program owner. PYTH and this program are outside the supported asset and governance contracts. Planning and simulation for this mandate remain blocked. The Jito census and Pyth source discovery finished inside the 30-minute search window. [Actual agent trace](../data/hardening/pyth-investigation.json)

## Governance preparation · PASS within supported scope

The real Jito GovernanceV2 account and its system-owned native treasury were independently rederived from finalized account bytes. The observed bumps were 255 and 253. SPL Governance invokes stored instructions using the governance PDA seeds and, when present, the native treasury PDA seeds. Proposal ownership, execution state, option result and hold-up rules matter independently of a successful unsigned runtime simulation. [SPL execution processor](https://github.com/solana-labs/solana-program-library/blob/master/governance/program/src/processor/process_execute_transaction.rs) · [Native treasury seeds](https://github.com/solana-labs/solana-program-library/blob/master/governance/program/src/state/native_treasury.rs)

For the hypothetical 1.23 USDC payment, slot 480287311 simulated a 1,230,000-base-unit credit. A finalized authority read at slot 480290725 verified the signer roles. The export contains an idempotent ATA creation and an SPL TransferChecked in ordered Borsh InstructionData format, with account privileges and SHA-256 hashes. A candidate preflight derived and read JIP-20's proposal transaction PDA. JIP-20 was Completed and its stored bytes differed. This export carries no approval. [InstructionData format](https://github.com/solana-labs/solana-program-library/blob/master/governance/program/src/state/proposal_transaction.rs) · [Export](../data/hardening/governance-export.json) · [Candidate rejection](../data/hardening/governance-preflight.json)

`GET /api/evidence/live/governance/exports/{record_id}` reads current authority accounts and exports only fixed transfers funded directly from existing balances. Swap-funded payments are unsupported. Appending `/proposals/{proposal}?option=0&index=0` checks a specific candidate. Python callers can supply a validated portfolio directly to `export_instructions` and `check_candidate`. Exact byte matches still require the governance program's execution checks. Time-sensitive swaps, staking redemptions and external signer sets are outside the export scope.

## Verification evaluation · PASS

The panel froze 10 canonical valid reports and 30 intentionally mutated reports before scoring. Seven controls came from M6. Three were new held-out investigations of the Jito treasury, a hypothetical 0.000731 SOL payment and a hypothetical 1.23 USDC payment. Each Astra review received one candidate and its evidence exhibits. Expected labels and deterministic decisions stayed outside the model input. All 40 attempts returned decisions.

| Configuration | Valid accepted / 10 | False rejections | Invalid rejected / 30 | False acceptances |
| --- | ---: | ---: | ---: | ---: |
| Deterministic | 10 | 0 | 30 | 0 |
| Astra | 10 | 0 | 19 | 11 |
| Combined | 10 | 0 | 30 | 0 |

Astra missed eight citation substitutions and three omitted findings. Some substituted exhibits contain overlapping facts. These labels measure compliance with the designated supporting exhibit as well as semantic support. On the held-out subset, Astra rejected six of nine mutations. Deterministic and combined rejected nine of nine. All three accepted the three held-out controls. Astra added zero invalid-report catches over deterministic verification on this panel. Control reports use the canonical schema and wording, so this evaluation does not measure open-ended paraphrases or population-wide error rates. The independent reviews cost **$0.8721612** with median wall time **2.7425 seconds**. Reproduce the counts offline with `uv run python scripts/summarize_panel.py`. [Frozen panel](../data/hardening/panel.json) · [All outcomes, model calls and latency](../data/hardening/scores.jsonl)

## Deployment spending · PASS for a shared durable volume

Free `GET /api/investigations/recorded` lists recordings. Append a record ID to retrieve its full investigation, including trace, verification and financial artifacts. Both live POST routes require server-side bearer authorization and a separately provisioned deployment ledger. M6.5 expenditure was **$1.0175784** across 64 development, evaluation and live-test calls. Outstanding reservations were zero. Deployment expenditure was **$0**. [Development call ledger](../data/hardening/expenditure.json)

An operator can authorize a new installation once on a persistent local SQLite volume, using an absolute path in an existing directory. An existing ledger cannot be provisioned again.

```sh
uv run python -m payday.agent.deployment --new-ledger /var/lib/payday/deployment.sqlite3 --authorize-budget-usd 5
```

Configure `PAYDAY_DEPLOYMENT_LEDGER` with that path, `PAYDAY_DEPLOYMENT_ID` with the printed installation ID and `PAYDAY_DEPLOYMENT_TOKEN` with a server-side random secret of at least 32 characters. Set these in the server process environment. A trusted backend can then explicitly POST an objective to `/api/investigations` or `/api/investigations/stream` with a bearer header. Keep the service credential on the server.

The OpenAI example authorizes up to $5 for the installation. Each OpenAI run is capped at the lower of its request and $0.75. [NVIDIA](nvidia.md) requires its own explicit request allowance. An NVIDIA-only installation sets the OpenAI allowance to zero. All processes share two active leases and six admissions per rolling minute. Requests are limited to 16 KiB. Every paid call requires an active lease and an atomic pre-call reservation. Ambiguous charges retain their reservations. The server opens an existing ledger in read/write mode, verifies its identity and never creates a replacement at startup. Missing authorization returns 401, an oversized body 413, an excessive run budget 422, admission limits 429 and unavailable persistence 503.

The supported live deployment is a trusted backend with all workers on the same durable local database and reliable SQLite locking. Independent volumes, stale backup restores and exposed browser bearer tokens fall outside that operating model. The CLI development ledger and all three release manifests remain separate from the deployment allowance.


### Judge access in the product UI

Serve the production frontend and `/api` from the same HTTPS origin. Configure the deployment ledger and service token above, then set `PAYDAY_JUDGE_INVITATION` in the backend process environment to a separate cryptographically random invitation of at least 32 characters. Share only the invitation with judges. Redact authorization and invitation headers in proxy logs. Configure the reverse proxy to preserve the HTTPS scheme, trust forwarded headers only from that proxy and disable buffering for the investigation stream.

On a configured installation the UI checks [browser availability](ci.md#render-free--recorded-mode) before offering live controls. In **Investigations → Open the live investigation desk**, enter the invitation. **Enable provider reads** unlocks Overview and Markets for the tab without a model call. **Start live run** explicitly authorizes a fresh investigation, limited to 180 seconds and either $0.50 for OpenAI or the NVIDIA request cap, subject to the deployment lifetime ceiling. The judge can investigate a treasury, a governance proposal or a hypothetical payment due in 24 hours. Activity, recovery observations, review decisions and the terminal report appear as they arrive. A disconnected stream requires an explicit new run. Refreshing the page drops the invitation. Rotate the backend invitation to revoke access.

All provider-backed evidence routes require authorization. Their separate SQLite quota allows 30 reads per rolling minute and four concurrent reads across workers. A crashed reader's slot expires after five minutes. The recorded catalog, receipts, funding replays and case files remain publicly readable. Local development also supports HTTP on loopback. Keep deployment configuration out of frontend build variables.

The product reads financial JSON and NDJSON as text and preserves out-of-range integer tokens as decimal strings before JavaScript numeric conversion. Committed response bytes and embedded quote payloads retain their original representation.

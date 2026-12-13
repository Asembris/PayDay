# Unsigned transaction preparation and simulation

Payday simulates a funding swap and its dependent payment together in one Solana v0 message. A separate swap-only simulation diagnoses the funding leg. Only the atomic message measures whether the recipient can actually be credited from the swap proceeds in the same bank.

## Recorded mainnet result

On December 11, 2026, a hypothetical 100 USDC payment used real Jito treasury accounts, fresh Helius and CoinGecko observations, and a Jupiter ExactIn quote. The treasury held 4 USDC before the simulation. The demo requested an additional 2 USDC of quote capacity above the 96 USDC shortfall and scoped the funding source to the treasury's classic SPL JitoSOL account. Its policy reserved 3,000,000 lamports per payment or conversion up front. The real proposal cases retain their original evidence and policy.

| Simulated quantity | Atomic result at slot 480239499 |
| --- | ---: |
| JitoSOL debited | 1.330175562 |
| Quoted USDC minimum at 50 bps slippage | 97.854834 |
| USDC credited by the swap | 98.329019 |
| USDC credited to the hypothetical recipient | 100.000000 |
| Closing treasury USDC | 2.329019 |
| Network fee | 5,000 lamports |
| Recipient token account creation | 754,475 lamports |
| Total treasury SOL debit | 759,475 lamports |
| Compute units | 196,340 |

The swap-only diagnostic at slot 480239497 consumed 181,578 compute units. Its fee and proceeds belong to that independent simulation. The atomic result above accounts for the complete payment exactly once.

A second run used the same funding evidence and the M3 default allowance of 100,000 lamports per operation. The swap-only diagnostic passed. At slot 480239502 the atomic message also completed in the runtime, but its 759,475 lamports of fee and rent exceeded the combined 200,000-lamport allowance. Payday returned `fee_budget` and withheld financial verification. All four RPC responses, original quote and instruction-builder payloads, lookup-table reads, unsigned messages and account changes are in the [recorded evidence](../data/simulation/hypothetical-usdc.json).

## Reproduce

From `backend`, run `uv run python -m payday.simulation_demo` for offline reconstruction and verification. Use `uv run python -m payday.simulation_demo --capture` for fresh observations and mainnet simulation. Capture mode writes `simulation.json` in a new directory under `.payday/captures/` after the funded and blocked outcomes verify. The committed example stays unchanged. Market prices, routes and account existence can change.

The quote response SHA-256 for the recorded swap is `3a03252b912116d43c8c234fb5df8391f043c3efab40b41a51477f28f2483d1f`. The raw builder request embeds that response exactly. Each instruction links to its quote and builder receipt or to its payment obligation. The compiled message hash binds the instruction bytes and account order. The simulation receipt binds the actual unsigned wire payload, fixed RPC options, observation time and result. RPC receipt hashes use normalized JSON. Token quantities are verified from integer base units.

## Python tools

- `payday.transaction_tools.prepare(api, inputs, plan) -> Prepared` re-evaluates the funding inputs under their original policy. It checks freshness, treasury ATA balances, required signers, the supported Jupiter ExactIn instruction layout, source and destination accounts, pools, encoded amounts, fee and slippage. It compiles verified address lookup tables and local System or SPL payment instructions into unsigned messages.
- `payday.simulation.simulate(api, inputs, prepared) -> SimulationReport` reconstructs the messages and rechecks policy and quote age. It requests mainnet simulation through Helius with a zero signature placeholder, `sigVerify=false`, `replaceRecentBlockhash=true` and a minimum bank slot. It reconciles runtime pre/post SOL and token balances with the returned account data, recipient credit, exact source debit, minimum proceeds, network fee and rent-exemption read. Missing evidence blocks verification. [Solana RPC specification](https://solana.com/docs/rpc/http/simulatetransaction)
- `SimulationResult.succeeded` describes the runtime result. `SimulationReport.verified` also requires financial reconciliation through the atomic payment. A preparation failure carries a reason code in `PreparationError`. A financial rejection retains the simulation receipt and its `blocked_code` and `blocked_reason`.

## Authority and supported scope

The recorded treasury is a governance PDA. The unsigned message names it as the required signer and fee payer to test program behavior. Signature verification is disabled for simulation. Real governance execution would require the controlling program to invoke the authorized instructions for the PDA and a signable transaction fee payer. The prepared message confers no governance authority. Every draft is unsigned, and every report records `governance_authorized=false` and `executed=false`.

Preparation supports one fixed-token obligation, a native SOL or classic SPL payment, and optionally one classic SPL-to-SPL Jupiter v6 ExactIn route. Payment setup can create the recipient's associated token account idempotently. Multi-swap plans, native wrapping, Token-2022 settlement, redemption instructions, extra Jupiter instructions, extra signers and unsupported route layouts are blocked. Fresh quotes and a new simulation are required for a new observation. [Jupiter instruction builder](https://dev.jup.ag/docs/api-reference/swap/swap-instructions)

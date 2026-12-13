# Development milestones

We built Payday entirely during the hackathon window, starting with the first commit on December 11, 2026. Acceptance criteria live in the [roadmap](roadmap.md).

| Milestone | Pull request | What it added | Write-up |
| --- | --- | --- | --- |
| M1 Foundation | [#1](https://github.com/Asembris/PayDay/pull/1) | FastAPI and LangGraph backend, React frontend, typed contracts, `Decimal`-only money, SPL Governance decoder, live API verification, secret and no-signing guards | [Architecture](architecture.md) · [API checks](api-capabilities.md) |
| M2 Evidence ingestion | [#2](https://github.com/Asembris/PayDay/pull/2) | Slot-bounded balances, CoinGecko markets, timed Jupiter quotes, governance payload reconciliation, the JIP-8 replay | [Demo cases](demo-cases.md) |
| M3 Funding engine | [#3](https://github.com/Asembris/PayDay/pull/3) | Deterministic, policy-constrained funding plans with CoinGecko price bands, volume and pool ceilings | [Funding engine](funding-engine.md) |
| M4 Simulation | [#4](https://github.com/Asembris/PayDay/pull/4) | Unsigned v0 messages and mainnet `simulateTransaction` reconciliation, including a rent-blocked payment | [Transaction simulation](transaction-simulation.md) |
| M5 Adaptive agent | [#5](https://github.com/Asembris/PayDay/pull/5) | Bounded LangGraph planner with metered spend, streaming and seven recorded investigations | [Adaptive agent](adaptive-agent.md) |
| M6 Verification | [#6](https://github.com/Asembris/PayDay/pull/6) | Independent Astra review plus deterministic rechecks, bounded revision, planted-lie trials | [Verification](verification.md) |
| M6.5 Hardening | [#7](https://github.com/Asembris/PayDay/pull/7) | Atomic multi-swap settlement, isolated deployment budgets, frozen 40-report panel, governance instruction export | [Backend hardening](backend-hardening.md) |
| M7 Product | [#8](https://github.com/Asembris/PayDay/pull/8) | The security-printing interface, investigation replays, judge access and live streaming | [Judge access](backend-hardening.md#judge-access-in-the-product-ui) |
| M7.5 CI/CD | [#9](https://github.com/Asembris/PayDay/pull/9) | Eleven parallel CI jobs behind a release gate, hardened container, offline assurance runner | [CI and release assurance](ci.md) |
| README showcase · Dec 12 | [#10](https://github.com/Asembris/PayDay/pull/10) | Animated introduction, judge walkthrough, product screenshots and evidence ledger | [Evidence ledger](claims.md) |
| NVIDIA provider · Dec 13 | [#11](https://github.com/Asembris/PayDay/pull/11) | Selectable Nemotron planner and independent reviewer, separate request accounting, frozen-panel comparison and four payment runs | [Provider evaluation](nvidia.md) |
| [M8 Evaluation and deployment](roadmap.md#m8--evaluation-hardening-and-submission) | [#12](https://github.com/Asembris/PayDay/pull/12) | Credential-free replays, isolated evidence captures and the Render Blueprint | [Final evaluation](evaluation.md) · [Render configuration](ci.md#render-free--recorded-mode) |
| Hosted demo | [#13](https://github.com/Asembris/PayDay/pull/13) | Published the demo link and clarified which features use recorded evidence | [Judge walkthrough](../README.md#judge-walkthrough) |

The [hosted demo](https://payday-61px.onrender.com) runs in recorded mode. The [video walkthrough](https://youtu.be/FPMsqcPzTjA) and [launch announcement](https://x.com/asembriss/status/2132213659237535951) are public.

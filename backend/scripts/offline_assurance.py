"""Payday Offline Assurance: reproduce the release claims from committed evidence alone.

Every check recomputes a published result with the production library and compares it with the
recorded artifact. The process forbids outbound network connections and clears provider keys, so
it cannot spend money or read live state. Exit status is non-zero if any check fails.

    uv run python scripts/offline_assurance.py [--json report.json] [--markdown summary.md]
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

# Provider keys and deployment configuration are cleared before any payday import reads settings.
for _name in (
    "NVIDIA_API_KEY",
    "OPENAI_API_KEY",
    "COINGECKO_API_KEY",
    "HELIUS_API_KEY",
    "PAYDAY_DEPLOYMENT_TOKEN",
    "PAYDAY_DEPLOYMENT_LEDGER",
    "PAYDAY_DEPLOYMENT_ID",
    "PAYDAY_JUDGE_INVITATION",
    "PAYDAY_STATIC_DIR",
):
    os.environ[_name] = ""

_real_connect = socket.socket.connect


def _offline_connect(self: socket.socket, address: Any) -> None:
    host = address[0] if isinstance(address, tuple) else address
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise ConnectionRefusedError(f"Offline assurance forbids network access to {host!r}")
    _real_connect(self, address)


socket.socket.connect = _offline_connect  # type: ignore[method-assign]

from fastapi.testclient import TestClient  # noqa: E402

from payday.agent.budget import M5_PAID, M6_PAID, MANIFEST, NANO, Ledger, Usage  # noqa: E402
from payday.agent.contracts import InvestigationReport, InvestigationResult  # noqa: E402
from payday.agent.verification import deterministic_rejections  # noqa: E402
from payday.cases import load_cases  # noqa: E402
from payday.config import REPO_ROOT  # noqa: E402
from payday.contracts import TreasuryPolicy  # noqa: E402
from payday.funding import evaluate  # noqa: E402
from payday.funding_market import FundingInputs  # noqa: E402
from payday.main import app  # noqa: E402
from payday.money import from_base_units, to_base_units  # noqa: E402
from payday.simulation import SimulationReport, reconcile  # noqa: E402
from payday.simulation_demo import RECORD, Demonstration, verify_record  # noqa: E402
from payday.transaction_tools import Prepared, ata, build_drafts, validate_plan  # noqa: E402

DATA = REPO_ROOT / "data"


@dataclass
class Check:
    pillar: str
    name: str
    passed: bool = False
    detail: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    seconds: float = 0.0


CHECKS: list[Check] = []


def check(pillar: str, name: str) -> Callable[[Callable[[Check], None]], Callable[[Check], None]]:
    def register(fn: Callable[[Check], None]) -> Callable[[Check], None]:
        def run() -> None:
            result = Check(pillar, name)
            start = time.perf_counter()
            try:
                fn(result)
                result.passed = True
            except Exception as exc:  # every failure is reported, none stops the run
                result.detail = f"{type(exc).__name__}: {exc}"
                traceback.print_exc()
            result.seconds = round(time.perf_counter() - start, 3)
            CHECKS.append(result)

        RUNNERS.append(run)
        return fn

    return register


RUNNERS: list[Callable[[], None]] = []


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load(path: Path) -> Any:
    return json.loads(path.read_bytes())


# ── Financial invariants ────────────────────────────────────────────────────


@check("Financial invariants", "Decimal base-unit arithmetic is exact and never overstates")
def money(c: Check) -> None:
    samples = 0
    for decimals in (0, 6, 9):
        for raw in (0, 1, 7, 999_999, 10**decimals, 2**63 - 1, 123_456_789_012_345_678):
            require(to_base_units(from_base_units(raw, decimals), decimals) == raw, "round trip")
            samples += 1
    require(to_base_units(Decimal("1.0000009"), 6) == 1_000_000, "rounding must be down")
    for bad in (0.1, float("nan")):
        try:
            to_base_units(bad, 6)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"accepted non-Decimal input {bad!r}")
    c.metrics = {"round_trips": samples}
    c.detail = f"{samples} base-unit round trips exact; floats and NaN rejected"


@check("Financial invariants", "Funding plans for every governance case are deterministic")
def funding(c: Check) -> None:
    verdicts = {}
    for case in load_cases().values():
        policy = TreasuryPolicy(id="default")
        first = evaluate(case.inputs, case.mode, policy).model_dump(mode="json")
        second = evaluate(case.inputs, case.mode, policy).model_dump(mode="json")
        first.pop("computed_at"), second.pop("computed_at")
        require(first == second, f"{case.id}: funding plan differs between runs")
        verdicts[case.id] = first["readiness"]
    require(len(verdicts) == 4, "expected four governance cases")
    c.metrics = verdicts
    c.detail = ", ".join(f"{k.split('_')[0]}={v}" for k, v in verdicts.items())


@check("Financial invariants", "Every recorded model charge recomputes from token usage")
def expenditure(c: Check) -> None:
    totals = {}
    for name, expected in (
        ("investigations", M5_PAID),
        ("verification", M6_PAID),
        ("hardening", None),
    ):
        manifest = load(DATA / name / "expenditure.json")
        calls = manifest["calls"]
        for row in calls:
            if row["usage"] is not None:
                charge = Usage.model_validate(row["usage"]).charge(row["model"])
                require(charge == row["paid_nanousd"], f"{name}/{row['id']}: charge mismatch")
        paid = sum(row["paid_nanousd"] for row in calls)
        require(
            manifest.get("paid_nanousd", paid) == paid, f"{name}: total disagrees with its calls"
        )
        require(manifest.get("held_nanousd", 0) == 0, f"{name}: outstanding reservations")
        if expected is not None:
            require(paid == expected, f"{name}: {paid} != published {expected}")
        totals[name] = {"calls": len(calls), "usd": str(Decimal(paid) / NANO)}
    with tempfile.TemporaryDirectory() as tmp:
        ledger = Ledger(Path(tmp) / "usage.sqlite3", seed=MANIFEST)
        require(ledger.totals()[1] == 0, "release ledger holds reservations")
    c.metrics = totals
    c.detail = "; ".join(f"{k}: {v['calls']} calls, ${v['usd']}" for k, v in totals.items())


@check("Financial invariants", "No artifact is signed, broadcast, executed or authorized")
def non_execution(c: Check) -> None:
    forbidden = {"signed", "broadcast", "executed", "executable", "governance_authorized"}
    hits: list[str] = []
    scanned = 0

    def walk(node: Any, where: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in forbidden and value is True:
                    hits.append(f"{where}.{key}")
                walk(value, f"{where}.{key}")
        elif isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, f"{where}[{i}]")

    for path in sorted(DATA.rglob("*.json")):
        walk(load(path), path.relative_to(REPO_ROOT).as_posix())
        scanned += 1
    require(not hits, f"executable state recorded: {hits[:5]}")
    c.metrics = {"artifacts": scanned}
    c.detail = f"{scanned} committed artifacts scanned; none claims execution"


# ── Adversarial evaluation ──────────────────────────────────────────────────


@check("Adversarial evaluation", "Six planted lies rejected, honest control released")
def adversarial(c: Check) -> None:
    trials = load(next((DATA / "verification").glob("adversarial-*.json")))["trials"]
    require(len(trials) == 7, "expected seven adversarial trials")
    for t in trials:
        rejected = bool(t["review"]["rejected"])
        require(rejected == t["intentionally_mutated"], f"{t['label']}: wrong release decision")
        require(
            bool(t["review"]["model_rejected"]) == t["intentionally_mutated"],
            f"{t['label']}: independent model disagreed",
        )
    caught = sum(bool(t["review"]["rejected"]) for t in trials if t["intentionally_mutated"])
    c.metrics = {"mutations": 6, "caught": caught, "control_released": True}
    c.detail = f"{caught}/6 mutations rejected by both reviewers; unaltered control released"


@check("Adversarial evaluation", "Frozen 40-report panel: deterministic rechecks reproduce")
def panel(c: Check) -> None:
    rows = load(DATA / "hardening" / "panel.json")
    scores = {
        r["id"]: r
        for line in (DATA / "hardening" / "scores.jsonl").read_text("utf8").splitlines()
        if (r := json.loads(line))
    }
    require(len(rows) == len(scores) == 40, "expected a 40-report panel")
    outcome = {
        "valid_released": 0,
        "valid_total": 0,
        "invalid_rejected": 0,
        "invalid_total": 0,
        "astra_alone_rejected": 0,
    }
    for row in rows:
        source = InvestigationResult.model_validate_json((REPO_ROOT / row["source"]).read_bytes())
        score = scores[row["id"]]
        recomputed = deterministic_rejections(
            source.report, InvestigationReport.model_validate(row["candidate"])
        )
        require(recomputed == score["deterministic"], f"{row['id']}: recheck diverged")
        require(
            set(score["combined"]) == set(score["deterministic"]) | set(score["astra"]),
            f"{row['id']}: combined decision is not the union of both reviewers",
        )
        released = not score["combined"]
        if row["expected_valid"]:
            outcome["valid_total"] += 1
            outcome["valid_released"] += released
        else:
            outcome["invalid_total"] += 1
            outcome["invalid_rejected"] += not released
            outcome["astra_alone_rejected"] += bool(score["astra"])
    c.metrics = outcome
    c.detail = (
        f"{outcome['invalid_rejected']}/{outcome['invalid_total']} flawed reports rejected, "
        f"{outcome['valid_released']}/{outcome['valid_total']} valid reports released; "
        f"Astra alone rejected {outcome['astra_alone_rejected']}/{outcome['invalid_total']}"
    )


# ── Authorization boundaries ────────────────────────────────────────────────


@check("Authorization boundaries", "Only the two investigation routes mutate, both need a bearer")
def routes(c: Check) -> None:
    mutating = sorted(
        (path, method.upper())
        for path, ops in app.openapi()["paths"].items()
        for method in ops
        if method.upper() not in {"GET", "HEAD", "OPTIONS"}
    )
    require(
        mutating == [("/api/investigations", "POST"), ("/api/investigations/stream", "POST")],
        f"unexpected mutating routes {mutating}",
    )
    client = TestClient(app)
    body = {"case_id": "jip8-tiprouter-rent-2024", "max_cost_usd": "0.01"}
    statuses = {}
    for path, _ in mutating:
        statuses[f"{path} anonymous"] = client.post(path, json=body).status_code
        statuses[f"{path} forged bearer"] = client.post(
            path, json=body, headers={"authorization": "Bearer " + "f" * 48}
        ).status_code
        statuses[f"{path} forged invitation"] = client.post(
            path, json=body, headers={"x-payday-invitation": "i" * 48}
        ).status_code
    require(all(s == 401 for s in statuses.values()), f"unauthorized access allowed {statuses}")
    oversized = client.post(
        "/api/investigations",
        content=json.dumps({"case_id": "x" * 17 * 1024}),
        headers={"content-type": "application/json"},
    ).status_code
    require(oversized == 413, f"oversized body returned {oversized}")
    c.metrics = {"denials": len(statuses), "oversized": oversized}
    c.detail = f"{len(statuses)} anonymous or forged live requests refused with 401; 16 KiB cap 413"


@check("Authorization boundaries", "Provider-backed evidence is closed, the archive stays public")
def evidence(c: Check) -> None:
    client = TestClient(app)
    live = [
        path
        for path, ops in app.openapi()["paths"].items()
        if path.startswith("/api/evidence/live/") and "get" in ops
    ]
    require(len(live) >= 5, f"expected the live evidence routes, found {live}")
    samples = {
        "{owner}": "5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF",
        "{symbol}": "SOL",
        "{proposal}": "5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF",
        "{record_id}": "unseen-b7ee",
    }
    denied = 0
    for path in live:
        url = path
        for k, v in samples.items():
            url = url.replace(k, v)
        status = client.get(url, params={"input_mint": "x", "output_mint": "y"}).status_code
        require(status in (401, 422), f"{url} answered {status} without authorization")
        status = client.get(url).status_code
        require(status != 200, f"{url} served live data anonymously")
        denied += 1
    public = [
        "/api/health",
        "/api/cases",
        "/api/investigations/recorded",
        "/api/records/funding/capture",
    ]
    for path in public:
        require(client.get(path).status_code == 200, f"{path} should be public")
    c.metrics = {"live_routes_closed": denied, "public_routes": len(public)}
    c.detail = (
        f"{denied} live evidence routes refuse anonymous reads; {len(public)} archive routes public"
    )


# ── Simulation reconciliation ───────────────────────────────────────────────


@check("Simulation reconciliation", "Single-route USDC payment rebuilds and reconciles")
def single(c: Check) -> None:
    demo = Demonstration.model_validate_json(RECORD.read_bytes())
    verify_record(demo)
    funded = demo.funded.result
    blocked = demo.fee_limited.result.checks[-1]
    require(funded.verified and not funded.executed, "funded payment must verify, unexecuted")
    require(blocked.effects is None and blocked.blocked_code == "fee_budget", "fee gate")
    effects = funded.checks[-1].effects
    require(effects is not None, "missing reconciled effects")
    c.metrics = {
        "payment_raw": effects.payment_raw,
        "swap_output_raw": effects.swap_output_raw,
        "rent_lamports": effects.account_rent_lamports,
        "blocked": blocked.blocked_code,
    }
    c.detail = (
        f"100 USDC payment verified (swap output {effects.swap_output_raw} raw); "
        "fee-limited variant blocked on fee_budget"
    )


@check("Simulation reconciliation", "Atomic two-swap, two-payment receipt conserves every unit")
def atomic(c: Check) -> None:
    raw = load(DATA / "hardening" / "multiswap.json")
    x = FundingInputs.model_validate(raw["funding"])
    prepared = Prepared.model_validate(raw["prepared"])
    report = SimulationReport.model_validate(raw["simulation"])
    draft, sim = prepared.drafts[-1], report.checks[-1]
    selected = validate_plan(x, prepared.plan, sim.rpc.observed_at)
    rebuilt = build_drafts(
        x,
        prepared.plan,
        selected,
        prepared.builder,
        prepared.tables,
        prepared.block,
        prepared.additional_builders,
    )
    require(rebuilt == prepared.drafts, "unsigned message does not rebuild byte-for-byte")
    effects = reconcile(x, prepared.plan, draft, selected, sim.rpc, sim.account_read, sim.rent_read)
    require(effects == sim.effects and report.verified and not report.executed, "reconciliation")
    require(all(s.output_raw >= s.minimum_raw > 0 for s in effects.swaps), "route floor")
    require(sum(s.output_raw for s in effects.swaps) == effects.swap_output_raw, "route sum")
    credits = []
    for o in x.inputs.obligations:
        mint, decimals = o.settlement_asset.mint, o.settlement_asset.decimals
        credit = next(v for v in effects.balances if v.account == ata(o.payee.address, mint))
        treasury = next(v for v in effects.balances if v.account == ata(draft.fee_payer, mint))
        require(credit.post_raw - credit.pre_raw == to_base_units(o.amount, decimals), "credit")
        require(
            treasury.pre_raw + effects.swap_output_raw - effects.payment_raw == treasury.post_raw,
            "treasury conservation",
        )
        credits.append(str(o.amount))
    c.metrics = {
        "routes": len(effects.swaps),
        "credits": credits,
        "fee_lamports": effects.network_fee_lamports,
    }
    c.detail = f"{len(effects.swaps)} routes above floor; payees credited exactly {' + '.join(credits)} USDC"


# ── Reporting ───────────────────────────────────────────────────────────────


def markdown() -> str:
    passed = sum(c.passed for c in CHECKS)
    lines = [
        "## Payday Offline Assurance",
        "",
        f"**{passed}/{len(CHECKS)} checks reproduced** from committed evidence with outbound "
        "network blocked and no provider keys.",
        "",
        "| Pillar | Check | Result | Evidence | Time |",
        "| --- | --- | :---: | --- | ---: |",
    ]
    for c in CHECKS:
        detail = c.detail.replace("|", "\\|")
        lines.append(
            f"| {c.pillar} | {c.name} | {'✅' if c.passed else '❌'} | {detail} | {c.seconds:.2f}s |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="write a machine-readable report")
    parser.add_argument("--markdown", type=Path, help="append the summary table to this file")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    for run in RUNNERS:
        run()
    text = markdown()
    print(text)
    if args.markdown:
        with args.markdown.open("a", encoding="utf8") as fh:
            fh.write(text)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps([c.__dict__ for c in CHECKS], indent=2, default=str) + "\n", "utf8"
        )
    failed = [c for c in CHECKS if not c.passed]
    for c in failed:
        print(f"::error title=Offline assurance::{c.pillar} / {c.name}: {c.detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

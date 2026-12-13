"""Offline report-level verification ablation from preserved individual reviews."""

import argparse
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from statistics import median

from payday.config import REPO_ROOT


def main():
    folder = REPO_ROOT / "data/hardening"
    panel = {r["id"]: r for r in json.loads((folder / "panel.json").read_bytes())}
    parser = argparse.ArgumentParser()
    parser.add_argument("--nvidia", type=str, help="Path to NVIDIA panel JSONL")
    args = parser.parse_args()
    model = "nvidia" if args.nvidia else "astra"
    scores = Path(args.nvidia) if args.nvidia else folder / "scores.jsonl"
    rows = [json.loads(line) for line in scores.read_text().splitlines()]
    assert len({r["id"] for r in rows}) == len(rows) and set(panel) == {r["id"] for r in rows}
    counts = {}
    for group, subset in (
        ("all", rows),
        ("held_out", [r for r in rows if panel[r["id"]]["held_out"]]),
    ):
        counts[group] = {}
        for method in ("deterministic", model, "combined"):
            totals = Counter(
                valid_accept=0, valid_reject=0, invalid_accept=0, invalid_reject=0, unavailable=0
            )
            for row in subset:
                if row[method] is None:
                    totals["unavailable"] += 1
                else:
                    valid = panel[row["id"]]["expected_valid"]
                    totals[
                        ("valid" if valid else "invalid")
                        + ("_reject" if row[method] else "_accept")
                    ] += 1
            counts[group][method] = totals
    output = dict(
        counts=counts,
        latency_ms_median=median(r["latency_ms"] for r in rows),
        **(
            {"nvidia_requests": sum(r["attempts"] for r in rows)}
            if args.nvidia
            else {
                "astra_cost_usd": str(
                    sum(Decimal(r["call"]["cost_usd"]) for r in rows if r.get("call"))
                )
            }
        ),
        **{
            f"additional_invalid_rejections_by_{model}": [
                r["id"]
                for r in rows
                if not panel[r["id"]]["expected_valid"] and not r["deterministic"] and r[model]
            ],
            f"missed_by_{model}": [
                r["id"] for r in rows if not panel[r["id"]]["expected_valid"] and r[model] == []
            ],
        },
    )
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()

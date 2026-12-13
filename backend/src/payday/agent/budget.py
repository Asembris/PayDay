"""Crash-safe shared spend ceiling for every billable M5 Responses call."""

import json
import os
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from pydantic import Field

from payday.config import REPO_ROOT
from payday.contracts.common import Frozen

NANO = 10**9
# All new calls share the additional M6.5 allowance, including planner and evaluation calls.
M5_PAID = 635369300
M6_PAID = 1234930300
CAP = M5_PAID + M6_PAID + 2 * NANO
LEDGER = REPO_ROOT / ".payday" / "m5-usage.sqlite3"
# Standard short context, nanodollars per token. See docs/adaptive-agent.md.
RATES = {
    "gpt-6.2-sol": (2000, 100, 2500, 5000, 10000),
    "gpt-6.2-astra": (8000, 400, 10000, 20000, 40000),
}


class AgentLimitError(RuntimeError):
    pass


class Usage(Frozen):
    input_tokens: int = Field(ge=0)
    cached_tokens: int = Field(ge=0)
    write_30m: int = Field(ge=0)
    write_12h: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    reasoning_tokens: int = Field(ge=0)

    def charge(self, model: str) -> int:
        ordinary = self.input_tokens - self.cached_tokens - self.write_30m - self.write_12h
        if ordinary < 0 or self.reasoning_tokens > self.output_tokens:
            raise AgentLimitError("Contradictory token usage; reservation retained")
        return sum(
            n * r
            for n, r in zip(
                (ordinary, self.cached_tokens, self.write_30m, self.write_12h, self.output_tokens),
                RATES[model],
                strict=True,
            )
        )


MANIFEST = REPO_ROOT / "data" / "investigations" / "expenditure.json"


class Ledger:
    def __init__(self, path: Path | None = None, *, seed: Path | None = None):
        service_default = path is None
        self.cap = CAP
        if path is None:
            path = Path(os.environ.get("PAYDAY_M5_LEDGER", str(LEDGER)))
            seed = MANIFEST
        if seed == MANIFEST and not MANIFEST.is_file():
            raise AgentLimitError("Missing M5 expenditure baseline")
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='deployment'").fetchone():
                raise AgentLimitError("Development calls cannot use the deployment ledger")
            db.execute(
                "CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, run TEXT, model TEXT, reserved INTEGER, paid INTEGER, usage TEXT, response TEXT)"
            )

            seeds = [seed] if seed else []
            if seed == MANIFEST:
                seeds.append(REPO_ROOT / "data/verification/expenditure.json")
            if service_default:
                seeds.append(REPO_ROOT / "data/hardening/expenditure.json")
            for manifest in seeds:
                if not manifest.is_file():
                    if seed == MANIFEST:
                        raise AgentLimitError("Missing release expenditure manifest")
                    continue
                # Carry development expenditure into a fresh development ledger. Matching calls are
                # already present on the original host; repeated imports are idempotent.
                records = json.loads(manifest.read_bytes())["calls"]
                if manifest == MANIFEST and sum(row["paid_nanousd"] for row in records) != M5_PAID:
                    raise AgentLimitError("Invalid M5 expenditure baseline")
                if (
                    manifest.name == "expenditure.json"
                    and manifest.parent.name == "verification"
                    and sum(row["paid_nanousd"] for row in records) != M6_PAID
                ):
                    raise AgentLimitError("Invalid M6 expenditure baseline")
                with db:
                    for row in records:
                        usage = row["usage"]
                        if (
                            usage is not None
                            and Usage.model_validate(usage).charge(row["model"])
                            != row["paid_nanousd"]
                        ):
                            raise AgentLimitError("Invalid release expenditure manifest")
                        db.execute(
                            "INSERT OR IGNORE INTO calls VALUES(?,?,?,?,?,?,?)",
                            (
                                row["id"],
                                row["run"],
                                row["model"],
                                row["reserved_nanousd"],
                                row["paid_nanousd"],
                                json.dumps(usage) if usage is not None else None,
                                row["response"],
                            ),
                        )

    def export(self, dest: Path) -> None:
        with closing(self.connect()) as db:
            calls = [
                dict(
                    id=i,
                    run=r,
                    model=m,
                    reserved_nanousd=bound,
                    paid_nanousd=paid,
                    usage=json.loads(u) if u else None,
                    response=response,
                )
                for i, r, m, bound, paid, u, response in db.execute(
                    "SELECT id,run,model,reserved,paid,usage,response FROM calls ORDER BY rowid"
                )
            ]
        paid, held = self.totals()
        dest.write_text(
            json.dumps(
                {
                    "pricing": "https://developers.openai.com/api/docs/pricing",
                    "paid_nanousd": paid,
                    "held_nanousd": held,
                    "calls": calls,
                },
                indent=2,
            )
            + "\n",
            encoding="utf8",
        )

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=3)

    def nvidia_allowance(self, db: sqlite3.Connection, configured: int) -> int:
        db.execute(
            "CREATE TABLE IF NOT EXISTS nvidia_calls(id TEXT PRIMARY KEY,run TEXT,model TEXT,usage TEXT,response TEXT)"
        )
        return configured

    def nvidia_count(self, run: str) -> int:
        with closing(self.connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='nvidia_calls'").fetchone():
                return 0
            return int(
                db.execute("SELECT count(*) FROM nvidia_calls WHERE run=?", (run,)).fetchone()[0]
            )

    def reserve_nvidia(self, run: str, model: str, cap: int, per_run: int) -> str:
        # Requests are the quota unit. Unknown responses permanently consume an attempt.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            cap = self.nvidia_allowance(db, cap)
            total, local = db.execute(
                "SELECT count(*),count(CASE WHEN run=? THEN 1 END) FROM nvidia_calls", (run,)
            ).fetchone()
            if total >= cap or local >= per_run:
                raise AgentLimitError("NVIDIA request allowance exhausted")
            key = uuid4().hex
            db.execute("INSERT INTO nvidia_calls VALUES(?,?,?,NULL,NULL)", (key, run, model))
            return key

    def settle_nvidia(self, key: str, usage: Usage, response: str) -> None:
        with closing(self.connect()) as db, db:
            updated = db.execute(
                "UPDATE nvidia_calls SET usage=?,response=? WHERE id=? AND usage IS NULL",
                (usage.model_dump_json(), response, key),
            )
            if updated.rowcount != 1:
                raise AgentLimitError("NVIDIA usage settlement failed")

    def reserve(self, run: str, model: str, body: bytes, max_output: int, run_usd: Decimal) -> str:
        # One token per UTF-8 byte, plus envelope/schema framing. Text-only requests, no hosted tools.
        limit = len(body) + 2048
        if limit > 32000 or model not in RATES or not 1 <= max_output <= 1024:
            raise AgentLimitError("Request exceeds priced short-context envelope")
        bound = limit * max(RATES[model][:4]) + max_output * RATES[model][4]
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            total, local = db.execute(
                "SELECT coalesce(sum(coalesce(paid,reserved)),0), coalesce(sum(CASE WHEN run=? THEN coalesce(paid,reserved) ELSE 0 END),0) FROM calls",
                (run,),
            ).fetchone()
            if total + bound > self.cap or local + bound > int(run_usd * NANO):
                raise AgentLimitError("OpenAI budget guard declined the next request")
            key = uuid4().hex
            db.execute("INSERT INTO calls VALUES(?,?,?,?,NULL,NULL,NULL)", (key, run, model, bound))
            return key

    def settle(self, key: str, model: str, usage: Usage, response: str) -> int:
        charge = usage.charge(model)
        with closing(self.connect()) as db, db:
            updated = db.execute(
                "UPDATE calls SET paid=?, usage=?, response=? WHERE id=? AND paid IS NULL AND model=? AND reserved>=?",
                (charge, usage.model_dump_json(), response, key, model, charge),
            )
            if updated.rowcount != 1:
                raise AgentLimitError("Usage exceeds reservation or duplicate settlement")
        return charge

    def totals(self, run: str | None = None) -> tuple[int, int]:
        with closing(self.connect()) as db:
            paid, held = db.execute(
                "SELECT coalesce(sum(paid),0),coalesce(sum(CASE WHEN paid IS NULL THEN reserved ELSE 0 END),0) FROM calls WHERE ? IS NULL OR run=?",
                (run, run),
            ).fetchone()
        return int(paid), int(held)

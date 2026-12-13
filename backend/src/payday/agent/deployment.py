"""Explicitly provisioned deployment budget on one durable local SQLite volume."""

import argparse
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from secrets import compare_digest
from time import time
from uuid import uuid4

from payday.agent.budget import NANO, AgentLimitError, Ledger

RUN_CAP = Decimal("0.75")


@dataclass(frozen=True)
class Deployment:
    path: Path
    installation: str

    @classmethod
    def authorized(cls, header: str | None) -> "Deployment":
        token = os.environ.get("PAYDAY_DEPLOYMENT_TOKEN", "")
        if (
            len(token) < 32
            or not header
            or not compare_digest(header.encode(), ("Bearer " + token).encode())
        ):
            raise PermissionError("Explicit live investigation authorization required")
        return cls(
            Path(os.environ.get("PAYDAY_DEPLOYMENT_LEDGER", "")),
            os.environ.get("PAYDAY_DEPLOYMENT_ID", ""),
        )


def provision(path: Path, budget: Decimal, *, nvidia_calls: int = 0) -> Deployment:
    if not 0 <= nvidia_calls <= 100000:
        raise ValueError("Invalid NVIDIA call allowance")
    raw = budget * NANO
    if (
        not path.is_absolute()
        or not 0 <= raw <= 5 * NANO
        or raw != int(raw)
        or (raw == 0 and not nvidia_calls)
    ):
        raise ValueError(
            "Specify an absolute persistent path and authorize NVIDIA calls or a positive budget up to $5"
        )
    # Exclusive creation. A partial initialization stays unusable after a crash.
    with path.open("xb"):
        pass
    instance = Deployment(path, uuid4().hex)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE deployment(id TEXT PRIMARY KEY, cap INTEGER NOT NULL)")
        db.execute("INSERT INTO deployment VALUES (?,?)", (instance.installation, int(raw)))
        db.execute(
            "CREATE TABLE calls(id TEXT PRIMARY KEY, run TEXT, model TEXT, reserved INTEGER NOT NULL, paid INTEGER, usage TEXT, response TEXT)"
        )
        db.execute(
            "CREATE TABLE admissions(id TEXT PRIMARY KEY, started REAL NOT NULL, until REAL NOT NULL)"
        )
        if nvidia_calls:
            db.execute("CREATE TABLE nvidia_budget(cap INTEGER NOT NULL)")
            db.execute("INSERT INTO nvidia_budget VALUES(?)", (nvidia_calls,))
            db.execute(
                "CREATE TABLE nvidia_calls(id TEXT PRIMARY KEY,run TEXT,model TEXT,usage TEXT,response TEXT)"
            )
            db.execute("""CREATE TRIGGER require_nvidia_admission BEFORE INSERT ON nvidia_calls
                WHEN NOT EXISTS(SELECT 1 FROM admissions WHERE id=NEW.run AND until>unixepoch())
                BEGIN SELECT RAISE(ABORT,'live admission required'); END""")
        db.execute("""CREATE TRIGGER require_live_admission BEFORE INSERT ON calls
            WHEN NOT EXISTS(SELECT 1 FROM admissions WHERE id=NEW.run AND until>unixepoch())
            BEGIN SELECT RAISE(ABORT,'live admission required'); END""")
    return instance


class DeploymentLedger(Ledger):
    def __init__(self, instance: Deployment):
        self.instance = instance
        self.path = instance.path
        with closing(self.connect()) as db:
            self.cap = int(db.execute("SELECT cap FROM deployment").fetchone()[0])

    def connect(self) -> sqlite3.Connection:
        if not self.path.is_absolute() or len(self.instance.installation) != 32:
            raise AgentLimitError("Deployment persistence is unconfigured")
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)
        try:
            db.execute("PRAGMA synchronous=FULL")
            rows = db.execute("SELECT id,cap FROM deployment").fetchall()
            if (
                len(rows) != 1
                or rows[0][0] != self.instance.installation
                or not 0 <= rows[0][1] <= 5 * NANO
            ):
                raise AgentLimitError("Deployment ledger identity or budget mismatch")
            if getattr(self, "cap", rows[0][1]) != rows[0][1]:
                raise AgentLimitError("Deployment budget changed during investigation")
        except Exception:
            db.close()
            raise
        return db

    def admit_read(self) -> str:
        """Share provider admission limits across workers and survive restarts."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS provider_reads(id TEXT PRIMARY KEY, started REAL, active INTEGER)"
            )
            now = time()
            # A crashed reader retains its concurrency slot for five minutes.
            db.execute("DELETE FROM provider_reads WHERE started < ?", (now - 300,))
            recent, active = db.execute(
                "SELECT count(CASE WHEN started>? THEN 1 END),coalesce(sum(active),0) FROM provider_reads",
                (now - 60,),
            ).fetchone()
            if recent >= 30 or active >= 4:
                raise AdmissionLimitError("Provider request limit reached")
            key = uuid4().hex
            db.execute("INSERT INTO provider_reads VALUES(?,?,1)", (key, now))
            return key

    def release_read(self, key: str) -> None:
        with closing(self.connect()) as db, db:
            db.execute("UPDATE provider_reads SET active=0 WHERE id=?", (key,))

    def nvidia_allowance(self, db: sqlite3.Connection, configured: int) -> int:
        if (
            db.execute(
                "SELECT count(*) FROM sqlite_master WHERE (type='table' AND name='nvidia_calls') OR (type='trigger' AND name='require_nvidia_admission')"
            ).fetchone()[0]
            != 2
        ):
            raise AgentLimitError("NVIDIA accounting or admission guard unavailable")
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='nvidia_budget'"
        ).fetchone():
            raise AgentLimitError("NVIDIA allowance not provisioned")
        rows = db.execute("SELECT cap FROM nvidia_budget").fetchall()
        if len(rows) != 1 or not 0 < rows[0][0] <= 100000:
            raise AgentLimitError("Invalid NVIDIA deployment budget")
        return int(rows[0][0])

    def reserve(self, run: str, model: str, body: bytes, max_output: int, run_usd: Decimal) -> str:
        try:
            return super().reserve(run, model, body, max_output, min(run_usd, RUN_CAP))
        except sqlite3.IntegrityError as exc:
            raise AgentLimitError("Live admission or reservation integrity check failed") from exc

    def time_remaining(self, lease: str) -> float:
        with closing(self.connect()) as db:
            row = db.execute("SELECT until FROM admissions WHERE id=?", (lease,)).fetchone()
            if row is None or row[0] - 10 <= time():
                raise AgentLimitError("Live admission expired before worker start")
            return max(0.0, float(row[0]) - 10 - time())

    def admit(self, timeout: int, *, nvidia: bool = False) -> str:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            committed = db.execute(
                "SELECT coalesce(sum(coalesce(paid,reserved)),0) FROM calls"
            ).fetchone()[0]
            if nvidia:
                cap = self.nvidia_allowance(db, 0)
                if db.execute("SELECT count(*) FROM nvidia_calls").fetchone()[0] >= cap:
                    raise AdmissionLimitError("NVIDIA allowance exhausted")
            elif committed >= self.cap:
                raise AdmissionLimitError("Deployment allowance exhausted")
            now = time()
            db.execute("DELETE FROM admissions WHERE started < ? AND until < ?", (now - 60, now))
            recent, active = db.execute(
                "SELECT count(CASE WHEN started>? THEN 1 END),count(CASE WHEN until>? THEN 1 END) FROM admissions",
                (now - 60, now),
            ).fetchone()
            if recent >= 6 or active >= 2:
                raise AdmissionLimitError("Live request rate or concurrency limit reached")
            key = uuid4().hex
            db.execute("INSERT INTO admissions VALUES(?,?,?)", (key, now, now + timeout + 10))
            return key

    def release(self, key: str) -> None:
        with closing(self.connect()) as db, db:
            db.execute("UPDATE admissions SET until=0 WHERE id=?", (key,))


class AdmissionLimitError(AgentLimitError):
    pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorize-budget-usd", required=True, type=Decimal)
    parser.add_argument("--new-ledger", required=True, type=Path)
    parser.add_argument("--authorize-nvidia-calls", type=int, default=0)
    args = parser.parse_args()
    print(
        provision(
            args.new_ledger, args.authorize_budget_usd, nvidia_calls=args.authorize_nvidia_calls
        ).installation
    )


if __name__ == "__main__":
    main()

"""Guards against committing credentials. Runs on every test invocation."""

import re
import subprocess

from payday.config import REPO_ROOT

PATTERNS = [
    re.compile(r"nvapi-[A-Za-z0-9_-]{20,}"),
    re.compile(r"sk-(proj-)?[A-Za-z0-9_\-]{20,}"),
    re.compile(r"CG-[A-Za-z0-9]{20,}"),
    re.compile(r"api-key=[0-9a-f]{8}-[0-9a-f]{4}"),
]


def _candidate_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [f for f in out.splitlines() if f]


def _env_values() -> list[str]:
    env = REPO_ROOT / ".env"
    if not env.exists():
        return []
    vals = []
    for line in env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if "KEY" in key.upper() and len(v) >= 12:
                vals.append(v)
    return vals


def test_env_file_is_ignored() -> None:
    assert ".env" not in _candidate_files()


def test_no_credentials_in_repository() -> None:
    secrets = _env_values()
    offenders = []
    for rel in _candidate_files():
        path = REPO_ROOT / rel
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if any(s in text for s in secrets) or any(p.search(text) for p in PATTERNS):
            offenders.append(rel)
    assert offenders == []

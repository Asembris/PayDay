"""Fresh CLI observations never replace the release evidence used for offline replay."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from payday.config import REPO_ROOT


def capture_directory() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = REPO_ROOT / ".payday" / "captures" / f"{stamp}-{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=False)
    print(f"Capture directory: {path}")
    return path

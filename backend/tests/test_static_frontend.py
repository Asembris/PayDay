"""Single-origin serving of the production frontend next to the API."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from payday.main import mount_frontend


def test_api_routes_win_and_frontend_is_served(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>Payday</title>", encoding="utf8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("export {};", encoding="utf8")
    (tmp_path.parent / "outside.txt").write_text("secret", encoding="utf8")
    app = FastAPI()

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    mount_frontend(app, tmp_path)
    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok"}
    assert "Payday" in client.get("/").text
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/missing.js").status_code == 404
    assert client.get("/../outside.txt").status_code == 404
    assert client.get("/%2e%2e/outside.txt").status_code == 404


def test_missing_build_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="index.html"):
        mount_frontend(FastAPI(), tmp_path)

from decimal import Decimal
from secrets import token_urlsafe

import pytest

from payday.agent.deployment import provision


@pytest.fixture
def deployment_auth(tmp_path, monkeypatch):
    instance = provision(tmp_path / "deployment.sqlite3", Decimal("5"), nvidia_calls=5)
    token = token_urlsafe(40)
    monkeypatch.setenv("PAYDAY_DEPLOYMENT_TOKEN", token)
    monkeypatch.setenv("PAYDAY_DEPLOYMENT_LEDGER", str(instance.path))
    monkeypatch.setenv("PAYDAY_DEPLOYMENT_ID", instance.installation)
    return {"Authorization": "Bearer " + token}

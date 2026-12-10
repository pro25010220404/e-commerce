import os
import tempfile
from pathlib import Path

import pytest

# 必须在导入 app 之前指向独立的测试库，避免污染开发数据
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="yanxuan-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_DIR / 'test.db'}"
os.environ.setdefault("AUTO_CREATE_TABLES", "true")


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def login(client):
    def _login(username: str, password: str) -> dict[str, str]:
        response = client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login

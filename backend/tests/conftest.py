import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aeops.api.auth import hash_password
from aeops.api.main import create_app
from aeops.config import Settings
from aeops.persistence.db import utcnow
from aeops.persistence.models import SessionRow
from aeops.plugins.registry import PluginRegistry
from tests.helpers import FakePlugin

DEMO = Path(__file__).resolve().parents[0] / "fixtures" / "demo_repo"


class Api:
    def __init__(self, client: TestClient, app, tmp: Path) -> None:
        self.c, self.app, self.tmp = client, app, tmp
        self.st = app.state.aeops

    def login(self, user: str, pw: str) -> dict[str, str]:
        r = self.c.post("/api/auth/login", json={"username": user, "password": pw})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}

    def expire(self, thread_id: str) -> None:
        with self.st.sf.begin() as s:
            s.get(SessionRow, thread_id).expires_at = utcnow() - timedelta(seconds=1)

    def ws_events(self, thread_id: str, headers: dict[str, str], n: int) -> list[dict]:
        token = headers["Authorization"].split()[1]
        with self.c.websocket_connect(f"/api/ws/sessions/{thread_id}?token={token}") as ws:
            return [ws.receive_json() for _ in range(n)]


@pytest.fixture
def make_api(tmp_path):
    clients = []

    def make(registry: PluginRegistry | None = None) -> Api:
        s = Settings(
            database_url=f"sqlite:///{tmp_path / 'app.db'}",
            checkpoint_path=str(tmp_path / "cp.db"),
            artifacts_dir=str(tmp_path / "artifacts"),
            admin_password="adminpw",
            jwt_secret="test-secret-test-secret-test-secret-32b",
            bcrypt_rounds=4,
            app_env="dev",
            qdrant_path=str(tmp_path / "qdrant"),
            embedder="hash",
        )
        app = create_app(s, registry)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        api = Api(client, app, tmp_path)
        for name in ("alice", "bob"):
            api.st.users.create(name, hash_password("pw", 4), "user")
        return api

    yield make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def fake_api(make_api):
    reg = PluginRegistry()
    fake = FakePlugin()
    reg.register(fake)
    reg.register(FakePlugin(name="aws", keywords=["ec2"]), enabled=False)
    api = make_api(reg)
    api.fake = fake
    fake.rt = api.st.rt
    return api


@pytest.fixture
def demo_repo(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(DEMO, repo, ignore=shutil.ignore_patterns("__pycache__"))
    return repo

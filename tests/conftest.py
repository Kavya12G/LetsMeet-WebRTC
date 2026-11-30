import os
import tempfile

# Must be set before any `app` module is imported, since settings and the engine load at import time.
_db_dir = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_db_dir}/test.db"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["ALLOWED_ORIGINS"] = "*"

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db.base import Base
from app.db.session import engine
from app.core.limiter import limiter
from app.api import ws


@pytest.fixture
def client():
    limiter.enabled = False
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    for state in (ws.rooms, ws.room_hosts, ws.user_names, ws.user_rooms, ws.waiting, ws.pending_removal):
        state.clear()
    ws.manager.active_connections.clear()
    # The context manager keeps one event loop for all WebSocket sessions in a test,
    # which the waiting room's asyncio.Event relies on.
    with TestClient(app) as c:
        yield c


def register_and_login(client, username: str) -> dict:
    email = f"{username}@example.com"
    r = client.post("/auth/register", json={"username": username, "email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    r = client.post("/auth/login", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return r.json()

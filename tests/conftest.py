import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Point DB to temp dir before importing server so the lifespan uses it
    monkeypatch.setenv("MISE_DB_PATH", str(tmp_path / "test.db"))

    import db
    import server

    importlib.reload(db)
    importlib.reload(server)
    server._tables_verified = False

    db.init_db()

    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def reset_client(tmp_path, monkeypatch):
    """Like client, but with MISE_ALLOW_RESET=1 to enable DELETE /api/meals."""
    monkeypatch.setenv("MISE_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("MISE_ALLOW_RESET", "1")

    import db
    import server

    importlib.reload(db)
    importlib.reload(server)
    server._tables_verified = False

    db.init_db()

    with TestClient(server.app) as c:
        yield c

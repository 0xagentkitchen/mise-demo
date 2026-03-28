"""Regression tests for bugs found and fixed in iterations 1-2.

Each test targets a specific bug that was previously fixed but had no
automated coverage. See ticket #48 for details.
"""


def test_meals_sorted_mon_to_sun(client):
    """Regression: meals must be returned in Mon-Sun order, not insertion order.

    Bug found in iter-1 (PR #32): meals were returned in insertion order,
    causing the weekly view to display days out of order.
    """
    # Insert meals out of order: Wed, Mon, Fri
    for day, name in [("wed", "Stir Fry"), ("mon", "Oatmeal"), ("fri", "Pizza")]:
        client.post(
            "/api/meals",
            json={
                "name": name,
                "day": day,
                "meal_type": "dinner",
                "ingredients": "",
            },
        )

    res = client.get("/api/meals")
    assert res.status_code == 200
    meals = res.json()
    days = [m["day"] for m in meals]
    assert days == ["mon", "wed", "fri"], f"Expected Mon→Wed→Fri order, got {days}"


def test_meals_sort_all_days(client):
    """Regression: full week sort order Mon through Sun."""
    day_order = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    # Insert in reverse order
    for day in reversed(day_order):
        client.post(
            "/api/meals",
            json={
                "name": f"Meal for {day}",
                "day": day,
                "meal_type": "lunch",
                "ingredients": "",
            },
        )

    res = client.get("/api/meals")
    days = [m["day"] for m in res.json()]
    assert days == day_order


def test_shopping_redirect(client):
    """Regression: GET /shopping must redirect to /#shopping.

    Bug found in iter-2 (PR #41): /shopping returned 404 instead of
    redirecting to the SPA hash route.
    """
    res = client.get("/shopping", follow_redirects=False)
    assert res.status_code == 307
    assert res.headers["location"] == "/#shopping"


def test_shopping_includes_extras_key(client):
    """Regression: GET /api/shopping response must include 'extras' key.

    The shopping list endpoint was updated to include ad-hoc extras.
    Ensure the response structure includes both 'items' and 'extras'.
    """
    res = client.get("/api/shopping")
    assert res.status_code == 200
    data = res.json()
    assert "items" in data
    assert "extras" in data
    assert isinstance(data["items"], list)
    assert isinstance(data["extras"], list)


def test_health_returns_503_on_db_failure(client, monkeypatch):
    """Health endpoint returns 503 when the database is unreachable."""
    import db

    monkeypatch.setattr(db, "get_db_path", lambda: "/nonexistent/dir/bad.db")
    res = client.get("/health")
    assert res.status_code == 503


def test_init_db_recovers_zero_byte_file(tmp_path):
    """Regression #151: init_db() must recover from a 0-byte DB file."""
    import importlib

    import db

    zero_db = tmp_path / "zero.db"
    zero_db.write_bytes(b"")  # create 0-byte file
    assert zero_db.stat().st_size == 0

    import os

    os.environ["MISE_DB_PATH"] = str(zero_db)
    try:
        importlib.reload(db)
        db.init_db()
        # After recovery, DB should have tables and be usable
        import sqlite3

        conn = sqlite3.connect(str(zero_db))
        conn.row_factory = sqlite3.Row
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        conn.close()
        assert "meals" in tables
        assert "shopping_extras" in tables
        assert zero_db.stat().st_size > 0
    finally:
        os.environ.pop("MISE_DB_PATH", None)


def test_health_recovers_when_tables_missing(client, tmp_path, monkeypatch):
    """Regression #196: get_conn() auto-recovers when tables are missing mid-run."""
    import sqlite3
    from pathlib import Path

    import db

    # Create a valid but empty SQLite DB (no tables)
    empty_db = tmp_path / "empty.db"
    sqlite3.connect(str(empty_db)).close()

    # Point get_db_path to the empty DB after lifespan has already run
    monkeypatch.setattr(db, "get_db_path", lambda: Path(str(empty_db)))
    # Reset table verification cache so get_conn() re-checks tables
    import server

    server._tables_verified = False
    # get_conn() should auto-recover by calling init_db()
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # Verify tables now exist
    conn = sqlite3.connect(str(empty_db))
    tables = {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()
    assert "meals" in tables
    assert "shopping_extras" in tables


def test_api_recovers_after_db_deleted(client, tmp_path, monkeypatch):
    """Regression #196: API endpoints recover after DB file is deleted mid-run."""
    from pathlib import Path

    import db

    # Use a DB in tmp_path that we can delete
    recoverable_db = tmp_path / "recoverable.db"
    monkeypatch.setattr(db, "get_db_path", lambda: Path(str(recoverable_db)))
    db.init_db()

    # Add a meal to confirm DB is working
    res = client.post(
        "/api/meals",
        json={"name": "Test", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    assert res.status_code == 200

    # Delete the DB file to simulate mid-run corruption
    recoverable_db.unlink()
    # Reset table verification cache so get_conn() re-checks tables
    import server

    server._tables_verified = False

    # API should auto-recover (tables re-created)
    res = client.get("/api/meals")
    assert res.status_code == 200
    # Data is lost but the endpoint works
    assert res.json() == []

    # Health should also be fine
    res = client.get("/health")
    assert res.status_code == 200


def test_api_recovers_after_db_corrupted(client, tmp_path, monkeypatch):
    """Regression #168: API endpoints recover after DB file is corrupted mid-run."""
    from pathlib import Path

    import db

    # Use a DB in tmp_path that we can corrupt
    corruptible_db = tmp_path / "corrupt.db"
    monkeypatch.setattr(db, "get_db_path", lambda: Path(str(corruptible_db)))
    db.init_db()

    # Confirm DB works
    res = client.post(
        "/api/meals",
        json={"name": "Test", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    assert res.status_code == 200

    # Write garbage to corrupt the DB file (non-zero but malformed)
    corruptible_db.write_bytes(b"this is not a valid sqlite database file!!")
    # Reset table verification cache so get_conn() re-checks tables
    import server

    server._tables_verified = False

    # API should auto-recover via get_conn() detecting DatabaseError
    res = client.get("/api/meals")
    assert res.status_code == 200
    # Data is lost but the endpoint works
    assert res.json() == []

    # Health should also be fine after recovery
    res = client.get("/health")
    assert res.status_code == 200


def test_get_conn_recovers_zero_byte_db(client, tmp_path, monkeypatch):
    """Regression #236: get_conn() recovers from 0-byte DB within one request."""
    from pathlib import Path

    import db
    import server

    zero_db = tmp_path / "zero.db"
    zero_db.write_bytes(b"")  # create 0-byte file
    assert zero_db.stat().st_size == 0

    monkeypatch.setattr(db, "get_db_path", lambda: Path(str(zero_db)))
    server._tables_verified = False

    # First API call should recover and succeed
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert zero_db.stat().st_size > 0

    # Subsequent calls should also work
    res = client.get("/api/meals")
    assert res.status_code == 200


def test_unhandled_error_returns_structured_json(tmp_path, monkeypatch):
    """Regression #154: unhandled exceptions return structured JSON, not bare text."""
    import importlib

    import db
    import server

    monkeypatch.setenv("MISE_DB_PATH", str(tmp_path / "test.db"))
    importlib.reload(db)
    importlib.reload(server)
    db.init_db()

    def boom(*_a, **_kw):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(db, "list_meals", boom)

    from starlette.testclient import TestClient

    with TestClient(server.app, raise_server_exceptions=False) as c:
        res = c.get("/api/meals")
    assert res.status_code == 500
    data = res.json()
    assert "detail" in data
    assert "error_code" in data
    assert data["error_code"] == "INTERNAL_ERROR"
    # Must not leak internal details
    assert "simulated failure" not in data["detail"]


def test_week_start_must_be_monday(client):
    """Regression #264: week_start must be a Monday; non-Monday dates are rejected.

    The week header showed Sunday-Saturday instead of Monday-Sunday because
    formatWeekStart used toISOString (UTC) instead of local date methods.
    Server-side validation ensures only Monday dates are accepted.
    """
    # Sunday date — should be rejected
    res = client.post(
        "/api/meals",
        json={
            "name": "Bad Date",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "",
            "week_start": "2026-03-15",  # Sunday
        },
    )
    assert res.status_code == 422

    # Monday date — should be accepted
    res = client.post(
        "/api/meals",
        json={
            "name": "Good Date",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "",
            "week_start": "2026-03-16",  # Monday
        },
    )
    assert res.status_code == 200


def test_undo_delete_works_when_slot_occupied(client):
    """Regression #257: undo-delete re-creates a meal with force=true.

    When a meal is deleted and another meal now occupies the same day/type
    slot, the undo POST must use ?force=true to bypass the 409 conflict.
    """
    # Create meal A, then delete it
    res = client.post(
        "/api/meals",
        json={"name": "Tacos", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    assert res.status_code == 200
    meal_a = res.json()

    client.delete(f"/api/meals/{meal_a['id']}")

    # Create meal B in the same slot
    res = client.post(
        "/api/meals",
        json={"name": "Pizza", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    assert res.status_code == 200

    # Undo: re-create meal A with force=true (simulates the undo handler)
    res = client.post(
        "/api/meals?force=true",
        json={
            "name": "Tacos",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "",
            "week_start": meal_a["week_start"],
        },
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Tacos"

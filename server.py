import logging
import os
import sqlite3
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

import db
from models import (
    Meal,
    MealCreate,
    ShoppingExtra,
    ShoppingExtraCreate,
    ShoppingItem,
    ShoppingList,
    validate_week_start_value,
)

WEB_DIR = Path(__file__).parent / "web"

logger = logging.getLogger(__name__)


def _git_commit_hash() -> str:
    """Return short git commit hash, or 'unknown' if not in a git repo."""
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                stderr=subprocess.DEVNULL,
                cwd=Path(__file__).parent,
            )
            .decode()
            .strip()
        )
    except Exception:
        return "unknown"


_COMMIT_HASH = _git_commit_hash()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        db.init_db()
    except Exception as exc:
        raise RuntimeError(
            f"Database initialisation failed — server cannot start: {exc}"
        ) from exc
    if os.environ.get("MISE_ALLOW_RESET"):
        logger.warning(
            "MISE_ALLOW_RESET is set — DELETE /api/meals is enabled. "
            "Do not run in production with this flag."
        )
    yield


app = FastAPI(
    title="Mise", description="Weekly meal planner and grocery list", lifespan=lifespan
)


class NoCacheStaticMiddleware(BaseHTTPMiddleware):
    """Set Cache-Control: no-store on static asset responses.

    Prevents the browser from serving stale JS/CSS after the server
    is updated, which was the root cause of #263.
    """

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static") or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response


app.add_middleware(NoCacheStaticMiddleware)

app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected error occurred. Please try again.",
            "error_code": "INTERNAL_ERROR",
        },
    )


_tables_verified = False


def get_conn() -> sqlite3.Connection:
    global _tables_verified
    db_path = db.get_db_path()
    # Proactively handle 0-byte (truncated) DB files before SQLite opens them.
    # sqlite3.connect() silently opens 0-byte files as empty databases, which
    # causes "no such table" errors downstream. Delete and recreate instead.
    if db_path.exists() and db_path.stat().st_size == 0:
        logger.warning("Detected 0-byte database file — re-initialising")
        _tables_verified = False
        db_path.unlink()
        db.init_db()
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        # Auto-recover if tables are missing (e.g. DB file deleted mid-run)
        # Only check on first call — set flag after successful verification
        if not _tables_verified:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            required = {"meals", "shopping_extras"}
            if not required.issubset(tables):
                logger.warning(
                    "Missing tables detected (%s) — re-initialising DB",
                    required - tables,
                )
                conn.close()
                db.init_db()
                conn = sqlite3.connect(db.get_db_path())
                conn.row_factory = sqlite3.Row
            _tables_verified = True
        return conn
    except (sqlite3.Error, OSError) as exc:
        # Corrupted or inaccessible DB — close, delete, re-init, and retry
        logger.warning("Database error detected (%s) — re-initialising", exc)
        _tables_verified = False
        try:
            conn.close()
        except Exception:
            pass
        db_path = db.get_db_path()
        if db_path.exists():
            db_path.unlink()
        db.init_db()
        _tables_verified = True
        conn = sqlite3.connect(db.get_db_path())
        conn.row_factory = sqlite3.Row
        return conn


@app.get("/health")
def health():
    try:
        conn = get_conn()
        conn.execute("SELECT COUNT(*) FROM meals").fetchone()
        conn.execute("SELECT COUNT(*) FROM shopping_extras").fetchone()
        conn.close()
        return {"status": "ok", "version": _COMMIT_HASH}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/shopping", include_in_schema=False)
def shopping():
    return RedirectResponse(url="/#shopping")


@app.post("/api/meals", response_model=Meal)
def create_meal(meal: MealCreate, force: bool = False):
    conn = get_conn()
    try:
        week = meal.week_start or db.current_week_start()
        if db.meal_exists(conn, meal.name.strip(), meal.day, meal.meal_type, week):
            raise HTTPException(
                status_code=409,
                detail=f"A meal named '{meal.name.strip()}' already exists for that day and type.",
            )
        if (
            not force
            and meal.meal_type != "snack"
            and db.day_type_has_meal(conn, meal.day, meal.meal_type, week)
        ):
            raise HTTPException(
                status_code=409,
                detail="A meal already exists for this day and meal type. Submit again to confirm.",
            )
        return db.create_meal(conn, meal)
    finally:
        conn.close()


@app.get("/api/meals", response_model=list[Meal])
def list_meals(week: str | None = None):
    conn = get_conn()
    try:
        return db.list_meals(conn, week=week)
    finally:
        conn.close()


@app.put("/api/meals/{meal_id}", response_model=Meal)
def update_meal(meal_id: int, meal: MealCreate):
    conn = get_conn()
    try:
        week = meal.week_start or db.current_week_start()
        if db.meal_exists(conn, meal.name.strip(), meal.day, meal.meal_type, week):
            # Check it's not the same meal being edited
            existing = conn.execute(
                "SELECT id FROM meals WHERE LOWER(name) = LOWER(?) AND day = ? "
                "AND meal_type = ? AND week_start = ? LIMIT 1",
                (meal.name.strip(), meal.day, meal.meal_type, week),
            ).fetchone()
            if existing and existing["id"] != meal_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"A meal named '{meal.name.strip()}' already exists for that day and type.",
                )
        if meal.meal_type != "snack" and db.day_type_has_meal(
            conn, meal.day, meal.meal_type, week, exclude_id=meal_id
        ):
            raise HTTPException(
                status_code=409,
                detail="A meal already exists for this day and meal type.",
            )
        updated = db.update_meal(conn, meal_id, meal)
        if not updated:
            raise HTTPException(status_code=404, detail="Meal not found")
        return updated
    finally:
        conn.close()


@app.post("/api/meals/copy-week", response_model=list[Meal])
def copy_week(source_week: str, target_week: str):
    for label, value in [("source_week", source_week), ("target_week", target_week)]:
        try:
            validate_week_start_value(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"{label}: {exc}")
    conn = get_conn()
    try:
        copied = db.copy_meals_from_week(conn, source_week, target_week)
        return copied
    finally:
        conn.close()


@app.get("/api/meals/templates")
def meal_templates():
    conn = get_conn()
    try:
        return db.get_meal_templates(conn)
    finally:
        conn.close()


@app.delete("/api/meals/{meal_id}")
def delete_meal(meal_id: int):
    conn = get_conn()
    try:
        deleted = db.delete_meal(conn, meal_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Meal not found")
        return {"ok": True}
    finally:
        conn.close()


@app.delete("/api/meals/day/{day}")
def clear_day_meals(day: str, week: str):
    valid_days = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
    if day not in valid_days:
        raise HTTPException(status_code=422, detail=f"Invalid day '{day}'")
    try:
        validate_week_start_value(week)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    conn = get_conn()
    try:
        deleted = db.delete_meals_by_day(conn, day, week)
        return {"deleted": deleted}
    finally:
        conn.close()


@app.delete("/api/meals")
def clear_all_meals():
    # Gated behind MISE_ALLOW_RESET=1 — for testing/demo use only
    if not os.environ.get("MISE_ALLOW_RESET"):
        raise HTTPException(
            status_code=403,
            detail=(
                "DELETE /api/meals is disabled. "
                "Set MISE_ALLOW_RESET=1 to enable it for testing or demo use."
            ),
        )
    conn = get_conn()
    try:
        deleted = db.clear_all_meals(conn)
        return {"deleted": deleted}
    finally:
        conn.close()


@app.get("/api/shopping", response_model=ShoppingList)
def get_shopping(week: str | None = None):
    conn = get_conn()
    try:
        w = week or db.current_week_start()
        items = db.get_shopping_list(conn, week=w)
        extras = db.list_shopping_extras(conn)
        return ShoppingList(
            items=[ShoppingItem(**i) for i in items],
            extras=[ShoppingExtra(**e) for e in extras],
        )
    finally:
        conn.close()


@app.post("/api/shopping/extras", response_model=ShoppingExtra)
def create_shopping_extra(extra: ShoppingExtraCreate):
    name = extra.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be empty")
    conn = get_conn()
    try:
        result = db.add_shopping_extra(conn, name)
        return ShoppingExtra(**result)
    finally:
        conn.close()


@app.delete("/api/shopping/extras/{extra_id}")
def delete_shopping_extra(extra_id: int):
    conn = get_conn()
    try:
        deleted = db.delete_shopping_extra(conn, extra_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Item not found")
        return {"ok": True}
    finally:
        conn.close()

# Mise — Design Principles

Mise en Place: a minimal weekly meal planner and grocery list web app.
KitchenLoop demo app — designed to evolve autonomously via UI-driven iterations.

## Architecture

- **server.py**: Single-file FastAPI app. All routes here. No routers, no blueprints.
- **models.py**: Pydantic models only. No logic.
- **db.py**: All SQLite logic. No business logic — just CRUD and aggregation.
- **web/**: Pure HTML/CSS/JS. No build step, no npm, no framework.

## Constraints (do not change without good reason)

- No ORM. Raw sqlite3 only. The schema is intentionally simple.
- No frontend framework. Vanilla JS + fetch API only.
- No authentication. Single-user local tool.
- Recipes are **explicitly excluded from the PoC** — they're the first obvious feature the loop should discover.

## Self-evolving feature runway

The PoC intentionally leaves these for the loop to discover:
1. Mark shopping items as bought (checkbox state)
2. Recipe library with search/filter
3. Ingredient-based "what can I make?" suggestions
4. Meal history + "cook again" shortcut
5. Dietary tags (vegetarian, gluten-free)
6. Per-person portions / serving size
7. Cost tracking (price per ingredient)
8. Household members / who's cooking
9. Weekly nutritional summary (text macros)
10. Export shopping list as clipboard text

## Test conventions

- `conftest.py` uses a temp SQLite DB per test (via MISE_DB_PATH env var)
- Smoke tests marked with `@pytest.mark.smoke`
- API tests use `httpx` via FastAPI TestClient

## UI test flows

See `kitchenloop.yaml` → `ui_tests.flows` for the full list.
Agent-browser flows test the frontend at http://localhost:8000.

"""Frontend regression tests using the FastAPI test client with HTML assertions.

Covers bugs #189 (Keep Adding reset), #206 (+Add unresponsive), #207 (Keep
Adding checkbox) by verifying HTML structure and API behaviors that underpin
the frontend JS logic.  See ticket #223.
"""


# -- HTML structure tests --------------------------------------------------


def test_index_serves_html(client):
    """The root URL serves the SPA index page."""
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "<title>" in res.text


def test_index_contains_meal_form(client):
    """Regression: the add-meal form must be present in the HTML."""
    html = client.get("/").text
    assert 'id="meal-form"' in html
    assert 'id="meal-name"' in html
    assert 'id="meal-day"' in html
    assert 'id="meal-type"' in html


def test_index_contains_keep_adding_checkbox(client):
    """Regression #207: the Keep Adding checkbox must be in the HTML."""
    html = client.get("/").text
    assert 'id="keep-adding"' in html
    assert 'type="checkbox"' in html


def test_index_loads_app_js(client):
    """Regression #206: app.js must be loaded so +Add buttons work."""
    html = client.get("/").text
    assert "app.js" in html


def test_app_js_serves_valid_js(client):
    """app.js must return 200 and be valid JavaScript (not 404)."""
    res = client.get("/static/app.js")
    assert res.status_code == 200
    assert "javascript" in res.headers.get("content-type", "")


def test_style_css_serves(client):
    """style.css must return 200."""
    res = client.get("/static/style.css")
    assert res.status_code == 200


# -- API behavior tests (frontend-critical paths) --------------------------


def test_duplicate_meal_returns_409(client):
    """Exact duplicate (name+day+type) returns 409 with descriptive message."""
    meal = {"name": "Tacos", "day": "mon", "meal_type": "dinner", "ingredients": "beef"}
    res1 = client.post("/api/meals", json=meal)
    assert res1.status_code == 200

    res2 = client.post("/api/meals", json=meal)
    assert res2.status_code == 409
    assert "already exists" in res2.json()["detail"]


def test_day_type_conflict_returns_409_with_force_hint(client):
    """Same day+type (different name) returns 409 with force hint."""
    client.post(
        "/api/meals",
        json={"name": "Tacos", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    res = client.post(
        "/api/meals",
        json={
            "name": "Burritos",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "",
        },
    )
    assert res.status_code == 409
    assert "Submit again to confirm" in res.json()["detail"]


def test_force_add_bypasses_day_type_conflict(client):
    """Adding with ?force=true bypasses the day+type conflict check."""
    client.post(
        "/api/meals",
        json={"name": "Tacos", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    res = client.post(
        "/api/meals?force=true",
        json={
            "name": "Burritos",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "",
        },
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Burritos"


def test_edit_duplicate_name_returns_409(client):
    """Editing a meal to duplicate another's name+day+type returns 409."""
    client.post(
        "/api/meals",
        json={"name": "Tacos", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    r2 = client.post(
        "/api/meals?force=true",
        json={
            "name": "Burritos",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "",
        },
    )
    meal2_id = r2.json()["id"]

    # Try to rename Burritos -> Tacos (same day+type = exact dup)
    res = client.put(
        f"/api/meals/{meal2_id}",
        json={"name": "Tacos", "day": "mon", "meal_type": "dinner", "ingredients": ""},
    )
    assert res.status_code == 409
    assert "already exists" in res.json()["detail"]


def test_meals_api_returns_list(client):
    """GET /api/meals returns a list (empty or populated)."""
    res = client.get("/api/meals")
    assert res.status_code == 200
    assert isinstance(res.json(), list)


def test_create_meal_returns_full_object(client):
    """POST /api/meals returns the created meal with all fields."""
    res = client.post(
        "/api/meals",
        json={
            "name": "Pasta",
            "day": "tue",
            "meal_type": "lunch",
            "ingredients": "noodles",
        },
    )
    assert res.status_code == 200
    meal = res.json()
    assert meal["name"] == "Pasta"
    assert meal["day"] == "tue"
    assert meal["meal_type"] == "lunch"
    assert "id" in meal

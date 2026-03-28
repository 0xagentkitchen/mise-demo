import pytest


@pytest.mark.smoke
def test_health_endpoint(client):
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert "version" in data


MEAL_PAYLOAD = {
    "name": "Spaghetti Bolognese",
    "day": "mon",
    "meal_type": "dinner",
    "ingredients": "pasta, beef mince, tomatoes",
}


def test_create_meal(client):
    res = client.post("/api/meals", json=MEAL_PAYLOAD)
    assert res.status_code == 200
    data = res.json()
    assert "id" in data
    assert data["name"] == MEAL_PAYLOAD["name"]
    assert data["day"] == MEAL_PAYLOAD["day"]
    assert data["meal_type"] == MEAL_PAYLOAD["meal_type"]


@pytest.mark.smoke
def test_list_meals_empty(client):
    res = client.get("/api/meals")
    assert res.status_code == 200
    assert res.json() == []


def test_list_meals_after_create(client):
    client.post("/api/meals", json=MEAL_PAYLOAD)
    res = client.get("/api/meals")
    assert res.status_code == 200
    meals = res.json()
    assert len(meals) == 1
    assert meals[0]["name"] == MEAL_PAYLOAD["name"]


def test_delete_meal(client):
    create_res = client.post("/api/meals", json=MEAL_PAYLOAD)
    meal_id = create_res.json()["id"]

    del_res = client.delete(f"/api/meals/{meal_id}")
    assert del_res.status_code == 200

    list_res = client.get("/api/meals")
    assert list_res.json() == []


def test_delete_nonexistent(client):
    res = client.delete("/api/meals/9999")
    assert res.status_code == 404


def test_duplicate_meal_returns_409(client):
    """Adding the same meal name+day+type+week twice returns 409 Conflict."""
    payload = {**MEAL_PAYLOAD, "week_start": "2026-03-16"}
    res1 = client.post("/api/meals", json=payload)
    assert res1.status_code == 200

    res2 = client.post("/api/meals", json=payload)
    assert res2.status_code == 409
    assert "already exists" in res2.json()["detail"]


def test_duplicate_meal_different_day_ok(client):
    """Same meal name on different days is allowed."""
    base = {**MEAL_PAYLOAD, "week_start": "2026-03-16"}
    res1 = client.post("/api/meals", json=base)
    assert res1.status_code == 200

    res2 = client.post("/api/meals", json={**base, "day": "tue"})
    assert res2.status_code == 200


def test_update_meal(client):
    res = client.post("/api/meals", json=MEAL_PAYLOAD)
    meal_id = res.json()["id"]

    updated = {
        **MEAL_PAYLOAD,
        "name": "Carbonara",
        "ingredients": "pasta, eggs, pancetta",
    }
    res = client.put(f"/api/meals/{meal_id}", json=updated)
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == "Carbonara"
    assert data["ingredients"] == "pasta, eggs, pancetta"
    assert data["id"] == meal_id


def test_update_nonexistent_meal(client):
    res = client.put("/api/meals/9999", json=MEAL_PAYLOAD)
    assert res.status_code == 404


def test_day_type_duplicate_returns_409(client):
    """Adding a different meal to the same day+type slot returns 409 warning."""
    base = {**MEAL_PAYLOAD, "week_start": "2026-03-16"}
    res1 = client.post("/api/meals", json=base)
    assert res1.status_code == 200

    different_meal = {**base, "name": "Tacos"}
    res2 = client.post("/api/meals", json=different_meal)
    assert res2.status_code == 409
    assert "Submit again to confirm" in res2.json()["detail"]


def test_day_type_duplicate_allowed_with_force(client):
    """Adding a different meal to same day+type slot succeeds with force=true."""
    base = {**MEAL_PAYLOAD, "week_start": "2026-03-16"}
    res1 = client.post("/api/meals", json=base)
    assert res1.status_code == 200

    different_meal = {**base, "name": "Tacos"}
    res2 = client.post("/api/meals?force=true", json=different_meal)
    assert res2.status_code == 200
    assert res2.json()["name"] == "Tacos"


def test_update_meal_duplicate_day_type(client):
    """Updating a meal's day+type to conflict with another meal returns 409."""
    base = {**MEAL_PAYLOAD, "week_start": "2026-03-16"}
    res1 = client.post("/api/meals", json=base)
    assert res1.status_code == 200

    res2 = client.post(
        "/api/meals?force=true", json={**base, "name": "Tacos", "day": "tue"}
    )
    assert res2.status_code == 200
    tacos_id = res2.json()["id"]

    # Try to move Tacos to mon/dinner — conflicts with Spaghetti Bolognese
    conflict = {**base, "name": "Tacos", "day": "mon"}
    res3 = client.put(f"/api/meals/{tacos_id}", json=conflict)
    assert res3.status_code == 409


def test_update_meal_same_slot_ok(client):
    """Updating a meal without changing its day+type slot should succeed."""
    base = {**MEAL_PAYLOAD, "week_start": "2026-03-16"}
    res1 = client.post("/api/meals", json=base)
    meal_id = res1.json()["id"]

    # Just rename the meal, keeping same slot
    updated = {**base, "name": "Spaghetti Carbonara"}
    res2 = client.put(f"/api/meals/{meal_id}", json=updated)
    assert res2.status_code == 200
    assert res2.json()["name"] == "Spaghetti Carbonara"


def test_create_meal_validation(client):
    # Missing required fields
    res = client.post("/api/meals", json={})
    assert res.status_code == 422

    # Missing day and meal_type
    res = client.post("/api/meals", json={"name": "Eggs"})
    assert res.status_code == 422


def test_meals_filtered_by_week(client):
    """Meals are filtered by week_start query parameter."""
    client.post(
        "/api/meals",
        json={**MEAL_PAYLOAD, "week_start": "2026-03-16"},
    )
    client.post(
        "/api/meals",
        json={**MEAL_PAYLOAD, "name": "Tacos", "week_start": "2026-03-23"},
    )
    res_w1 = client.get("/api/meals?week=2026-03-16")
    assert len(res_w1.json()) == 1
    assert res_w1.json()[0]["name"] == "Spaghetti Bolognese"

    res_w2 = client.get("/api/meals?week=2026-03-23")
    assert len(res_w2.json()) == 1
    assert res_w2.json()[0]["name"] == "Tacos"

    res_all = client.get("/api/meals")
    assert len(res_all.json()) == 2


def test_clear_all_meals_forbidden_without_flag(client):
    """DELETE /api/meals returns 403 when MISE_ALLOW_RESET is not set."""
    res = client.delete("/api/meals")
    assert res.status_code == 403
    assert "MISE_ALLOW_RESET" in res.json()["detail"]


def test_clear_all_meals_allowed_with_flag(reset_client):
    """DELETE /api/meals succeeds when MISE_ALLOW_RESET=1."""
    reset_client.post("/api/meals", json=MEAL_PAYLOAD)
    res = reset_client.delete("/api/meals")
    assert res.status_code == 200
    assert res.json()["deleted"] == 1
    assert reset_client.get("/api/meals").json() == []


# --- Copy-week endpoint tests ---


def test_copy_week_happy_path(client):
    """Copying meals from a populated week to an empty week succeeds."""
    source = "2026-03-16"  # Monday
    target = "2026-03-23"  # Next Monday
    meal1 = {**MEAL_PAYLOAD, "week_start": source}
    meal2 = {
        **MEAL_PAYLOAD,
        "name": "Tacos",
        "day": "tue",
        "meal_type": "lunch",
        "week_start": source,
    }
    client.post("/api/meals", json=meal1)
    client.post("/api/meals", json=meal2)

    res = client.post(f"/api/meals/copy-week?source_week={source}&target_week={target}")
    assert res.status_code == 200
    copied = res.json()
    assert len(copied) == 2
    assert {m["name"] for m in copied} == {"Spaghetti Bolognese", "Tacos"}
    assert all(m["week_start"] == target for m in copied)

    # Verify target week now has the meals
    target_meals = client.get(f"/api/meals?week={target}").json()
    assert len(target_meals) == 2


def test_copy_week_skips_duplicates(client):
    """Copying skips meals that already exist in the target week."""
    source = "2026-03-16"
    target = "2026-03-23"
    meal = {**MEAL_PAYLOAD, "week_start": source}
    client.post("/api/meals", json=meal)

    # Pre-create the same meal in the target week
    client.post("/api/meals", json={**MEAL_PAYLOAD, "week_start": target})

    res = client.post(f"/api/meals/copy-week?source_week={source}&target_week={target}")
    assert res.status_code == 200
    copied = res.json()
    assert len(copied) == 0  # Duplicate skipped

    # Target week should still have just the one meal
    target_meals = client.get(f"/api/meals?week={target}").json()
    assert len(target_meals) == 1


def test_copy_week_empty_source(client):
    """Copying from an empty source week returns an empty list."""
    res = client.post(
        "/api/meals/copy-week?source_week=2026-03-16&target_week=2026-03-23"
    )
    assert res.status_code == 200
    assert res.json() == []

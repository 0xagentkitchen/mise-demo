import pytest


MEAL_PAYLOAD = {
    "name": "Pasta",
    "day": "mon",
    "meal_type": "dinner",
    "ingredients": "pasta, tomatoes, garlic",
}


@pytest.mark.smoke
def test_clear_all_meals_returns_empty(reset_client):
    """After DELETE /api/meals, GET /api/meals returns []."""
    reset_client.post("/api/meals", json=MEAL_PAYLOAD)
    meals = reset_client.get("/api/meals").json()
    assert len(meals) == 1

    res = reset_client.delete("/api/meals")
    assert res.status_code == 200
    assert res.json()["deleted"] == 1

    empty = reset_client.get("/api/meals").json()
    assert empty == []


@pytest.mark.smoke
def test_shopping_empty_after_clear(reset_client):
    """After clearing all meals, GET /api/shopping returns empty items list."""
    reset_client.post("/api/meals", json=MEAL_PAYLOAD)
    reset_client.delete("/api/meals")

    res = reset_client.get("/api/shopping")
    assert res.status_code == 200
    data = res.json()
    assert data["items"] == []
    assert data["extras"] == []


def test_meal_plan_empty_state_json_structure(client):
    """GET /api/meals returns a list (not null or object) when empty."""
    res = client.get("/api/meals")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    assert len(data) == 0


def test_shopping_empty_state_json_structure(client):
    """GET /api/shopping returns {items: []} structure when no meals exist."""
    res = client.get("/api/shopping")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, dict)
    assert "items" in data
    assert isinstance(data["items"], list)
    assert len(data["items"]) == 0

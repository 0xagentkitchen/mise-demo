import pytest


@pytest.mark.smoke
def test_shopping_empty(client):
    res = client.get("/api/shopping")
    assert res.status_code == 200
    data = res.json()
    assert data["items"] == []
    assert data["extras"] == []


def test_shopping_from_meal(client):
    client.post(
        "/api/meals",
        json={
            "name": "Avocado Toast",
            "day": "sat",
            "meal_type": "breakfast",
            "ingredients": "avocado, bread, lemon",
        },
    )
    res = client.get("/api/shopping")
    assert res.status_code == 200
    names = [item["name"] for item in res.json()["items"]]
    assert "Avocado" in names
    assert "Bread" in names
    assert "Lemon" in names


def test_shopping_deduplication(client):
    client.post(
        "/api/meals",
        json={
            "name": "Guacamole",
            "day": "fri",
            "meal_type": "lunch",
            "ingredients": "avocado, lime, salt",
        },
    )
    client.post(
        "/api/meals",
        json={
            "name": "Avocado Toast",
            "day": "sat",
            "meal_type": "breakfast",
            "ingredients": "Avocado, bread, lemon",
        },
    )
    res = client.get("/api/shopping")
    names = [item["name"] for item in res.json()["items"]]
    # "avocado" appears in both meals — should appear only once
    assert names.count("Avocado") == 1


def test_shopping_ingredient_with_special_chars(client):
    """Regression: ingredients with & or < in name must be returned verbatim."""
    client.post(
        "/api/meals",
        json={
            "name": "Stir Fry",
            "day": "wed",
            "meal_type": "dinner",
            "ingredients": "Beef & Broccoli, soy sauce",
        },
    )
    res = client.get("/api/shopping")
    assert res.status_code == 200
    names = [item["name"] for item in res.json()["items"]]
    # Name must come back as plain text — not HTML-entity-encoded
    assert "Beef & Broccoli" in names
    assert "&amp;" not in " ".join(names)


def test_shopping_sorted(client):
    client.post(
        "/api/meals",
        json={
            "name": "Stir Fry",
            "day": "wed",
            "meal_type": "dinner",
            "ingredients": "zucchini, broccoli, garlic, soy sauce",
        },
    )
    res = client.get("/api/shopping")
    names = [item["name"] for item in res.json()["items"]]
    assert names == sorted(names)


def test_shopping_quantities(client):
    """Ingredients with quantity prefixes are parsed correctly."""
    client.post(
        "/api/meals",
        json={
            "name": "Stir Fry",
            "day": "wed",
            "meal_type": "dinner",
            "ingredients": "2 lbs chicken, 1 cup rice, garlic",
        },
    )
    res = client.get("/api/shopping")
    items = {i["name"]: i["quantity"] for i in res.json()["items"]}
    assert items["Chicken"] == "2 lbs"
    assert items["Rice"] == "1 cup"
    assert items["Garlic"] == ""


def test_add_shopping_extra(client):
    res = client.post("/api/shopping/extras", json={"name": "Paper towels"})
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == "Paper towels"
    assert "id" in data


def test_extras_appear_in_shopping(client):
    client.post("/api/shopping/extras", json={"name": "Dish soap"})
    res = client.get("/api/shopping")
    extras = res.json()["extras"]
    assert len(extras) == 1
    assert extras[0]["name"] == "Dish soap"


def test_delete_shopping_extra(client):
    create_res = client.post("/api/shopping/extras", json={"name": "Sponges"})
    extra_id = create_res.json()["id"]
    del_res = client.delete(f"/api/shopping/extras/{extra_id}")
    assert del_res.status_code == 200

    res = client.get("/api/shopping")
    assert res.json()["extras"] == []


def test_delete_nonexistent_extra(client):
    res = client.delete("/api/shopping/extras/9999")
    assert res.status_code == 404


def test_shopping_scoped_to_week(client):
    """Shopping list only includes ingredients from the requested week."""
    client.post(
        "/api/meals",
        json={
            "name": "Pasta",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "pasta, tomatoes",
            "week_start": "2026-03-16",
        },
    )
    client.post(
        "/api/meals",
        json={
            "name": "Tacos",
            "day": "tue",
            "meal_type": "dinner",
            "ingredients": "tortillas, beef",
            "week_start": "2026-03-23",
        },
    )
    # Week 1 should only have pasta ingredients
    res_w1 = client.get("/api/shopping?week=2026-03-16")
    names_w1 = [item["name"] for item in res_w1.json()["items"]]
    assert "Pasta" in names_w1
    assert "Tomatoes" in names_w1
    assert "Tortillas" not in names_w1
    assert "Beef" not in names_w1

    # Week 2 should only have taco ingredients
    res_w2 = client.get("/api/shopping?week=2026-03-23")
    names_w2 = [item["name"] for item in res_w2.json()["items"]]
    assert "Tortillas" in names_w2
    assert "Beef" in names_w2
    assert "Pasta" not in names_w2


def test_shopping_includes_meals_field(client):
    """Shopping items include the 'meals' field listing source meal names."""
    client.post(
        "/api/meals",
        json={
            "name": "Avocado Toast",
            "day": "sat",
            "meal_type": "breakfast",
            "ingredients": "avocado, bread",
        },
    )
    res = client.get("/api/shopping")
    items = {i["name"]: i for i in res.json()["items"]}
    assert "meals" in items["Avocado"]
    assert items["Avocado"]["meals"] == ["Avocado Toast"]


def test_shopping_items_have_category(client):
    """Shopping items include a category field for grouping."""
    client.post(
        "/api/meals",
        json={
            "name": "Stir Fry",
            "day": "wed",
            "meal_type": "dinner",
            "ingredients": "chicken, broccoli, soy sauce, rice",
        },
    )
    res = client.get("/api/shopping")
    items = {i["name"]: i for i in res.json()["items"]}
    assert items["Chicken"]["category"] == "Protein"
    assert items["Broccoli"]["category"] == "Produce"
    assert items["Soy Sauce"]["category"] == "Pantry"
    assert items["Rice"]["category"] == "Pantry"


def test_shopping_unknown_ingredient_category_is_other(client):
    """Unknown ingredients get 'Other' category."""
    client.post(
        "/api/meals",
        json={
            "name": "Mystery Dish",
            "day": "mon",
            "meal_type": "dinner",
            "ingredients": "xylophone flakes",
        },
    )
    res = client.get("/api/shopping")
    items = {i["name"]: i for i in res.json()["items"]}
    assert items["Xylophone Flakes"]["category"] == "Other"


def test_shopping_quantity_aggregation_same_unit(client):
    """Quantities for the same ingredient with the same unit are summed."""
    client.post(
        "/api/meals",
        json={
            "name": "Stir Fry",
            "day": "wed",
            "meal_type": "dinner",
            "ingredients": "2 cups rice, 1 lbs chicken",
        },
    )
    client.post(
        "/api/meals",
        json={
            "name": "Fried Rice",
            "day": "thu",
            "meal_type": "lunch",
            "ingredients": "3 cups rice, 0.5 lbs chicken",
        },
    )
    res = client.get("/api/shopping")
    items = {i["name"]: i for i in res.json()["items"]}
    assert items["Rice"]["quantity"] == "5 cups"
    assert items["Chicken"]["quantity"] == "1.5 lbs"


def test_shopping_quantity_aggregation_different_units(client):
    """Quantities with different units are concatenated with '+'."""
    client.post(
        "/api/meals",
        json={
            "name": "Stir Fry",
            "day": "wed",
            "meal_type": "dinner",
            "ingredients": "2 cups rice",
        },
    )
    client.post(
        "/api/meals",
        json={
            "name": "Sushi",
            "day": "thu",
            "meal_type": "lunch",
            "ingredients": "500 g rice",
        },
    )
    res = client.get("/api/shopping")
    items = {i["name"]: i for i in res.json()["items"]}
    assert items["Rice"]["quantity"] == "2 cups + 500 g"


def test_shopping_shared_ingredient_lists_both_meals(client):
    """A shared ingredient from multiple meals lists all source meal names."""
    client.post(
        "/api/meals",
        json={
            "name": "Guacamole",
            "day": "fri",
            "meal_type": "lunch",
            "ingredients": "avocado, lime",
        },
    )
    client.post(
        "/api/meals",
        json={
            "name": "Avocado Toast",
            "day": "sat",
            "meal_type": "breakfast",
            "ingredients": "avocado, bread",
        },
    )
    res = client.get("/api/shopping")
    items = {i["name"]: i for i in res.json()["items"]}
    assert "Avocado" in items
    meals = items["Avocado"]["meals"]
    assert "Guacamole" in meals
    assert "Avocado Toast" in meals
    assert len(meals) == 2

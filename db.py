import logging
import os
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from models import Meal, MealCreate

logger = logging.getLogger(__name__)

_QTY_PATTERN = re.compile(
    r"^(\d+(?:\.\d+)?(?:\s*/\s*\d+)?)\s*"
    r"(lbs?|oz|kg|g|cups?|tbsp|tsp|ml|l|bunch|cans?|cloves?|pieces?|pkg|packages?|gallons?|qt|pt)?\s+"
    r"(.+)$",
    re.IGNORECASE,
)


def parse_ingredient(raw: str) -> tuple[str, str]:
    """Parse a raw ingredient string into (name, quantity).

    Returns (name, quantity) where quantity may be empty.
    """
    text = raw.strip()
    m = _QTY_PATTERN.match(text)
    if m:
        amount, unit, name = m.group(1), m.group(2), m.group(3)
        qty = f"{amount} {unit}".strip() if unit else amount
        return name.strip(), qty
    return text, ""


def current_week_start() -> str:
    """Return the Monday of the current week as YYYY-MM-DD."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    return monday.isoformat()


def get_db_path() -> Path:
    env_path = os.environ.get("MISE_DB_PATH")
    if env_path:
        return Path(env_path)
    base = Path(__file__).parent
    db_dir = base / ".kitchenloop"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "mise.db"


def init_db() -> None:
    db_path = get_db_path()
    # Detect and recover from 0-byte (truncated/corrupted) DB files
    if db_path.exists() and db_path.stat().st_size == 0:
        logger.warning(
            "Detected 0-byte database file at %s — deleting and recreating", db_path
        )
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                day TEXT NOT NULL,
                meal_type TEXT NOT NULL,
                ingredients TEXT NOT NULL DEFAULT '',
                week_start TEXT NOT NULL DEFAULT '',
                image_url TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shopping_extras (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL
            )
            """
        )
        conn.commit()
        # Migrate: add week_start column if missing (existing DBs)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(meals)").fetchall()]
        if "week_start" not in cols:
            conn.execute(
                "ALTER TABLE meals ADD COLUMN week_start TEXT NOT NULL DEFAULT ''"
            )
            conn.execute(
                "UPDATE meals SET week_start = ? WHERE week_start = ''",
                (current_week_start(),),
            )
            conn.commit()
        # Migrate: add image_url column if missing (existing DBs)
        if "image_url" not in cols:
            conn.execute(
                "ALTER TABLE meals ADD COLUMN image_url TEXT NOT NULL DEFAULT ''"
            )
            conn.commit()
            # Re-read columns after migration
            cols = [r[1] for r in conn.execute("PRAGMA table_info(meals)").fetchall()]
        # Verify tables are accessible (catches 0-byte / corrupted DB files)
        conn.execute("SELECT COUNT(*) FROM meals").fetchone()
        conn.execute("SELECT COUNT(*) FROM shopping_extras").fetchone()
    finally:
        conn.close()


def meal_exists(
    conn: sqlite3.Connection, name: str, day: str, meal_type: str, week_start: str
) -> bool:
    """Check if a meal with the same name, day, type, and week already exists."""
    row = conn.execute(
        "SELECT 1 FROM meals WHERE LOWER(name) = LOWER(?) AND day = ? "
        "AND meal_type = ? AND week_start = ? LIMIT 1",
        (name, day, meal_type, week_start),
    ).fetchone()
    return row is not None


def day_type_has_meal(
    conn: sqlite3.Connection,
    day: str,
    meal_type: str,
    week_start: str,
    exclude_id: int | None = None,
) -> bool:
    """Check if any meal already exists for the given day+type+week slot."""
    if exclude_id is not None:
        row = conn.execute(
            "SELECT 1 FROM meals WHERE day = ? AND meal_type = ? AND week_start = ? AND id != ? LIMIT 1",
            (day, meal_type, week_start, exclude_id),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT 1 FROM meals WHERE day = ? AND meal_type = ? AND week_start = ? LIMIT 1",
            (day, meal_type, week_start),
        ).fetchone()
    return row is not None


def _row_to_meal(row: sqlite3.Row) -> Meal:
    """Convert a database row to a Meal model."""
    return Meal(
        id=row["id"],
        name=row["name"],
        day=row["day"],
        meal_type=row["meal_type"],
        ingredients=row["ingredients"],
        week_start=row["week_start"],
        image_url=row["image_url"] if "image_url" in row.keys() else "",
    )


def create_meal(conn: sqlite3.Connection, meal: MealCreate) -> Meal:
    week = meal.week_start or current_week_start()
    cursor = conn.execute(
        "INSERT INTO meals (name, day, meal_type, ingredients, week_start, image_url) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            meal.name,
            meal.day,
            meal.meal_type,
            meal.ingredients or "",
            week,
            meal.image_url or "",
        ),
    )
    conn.commit()
    meal_id = cursor.lastrowid
    row = conn.execute("SELECT * FROM meals WHERE id = ?", (meal_id,)).fetchone()
    return _row_to_meal(row)


_DAY_ORDER = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_CASE = " ".join(f"WHEN '{d}' THEN {i}" for i, d in enumerate(_DAY_ORDER))


def list_meals(conn: sqlite3.Connection, week: str | None = None) -> list[Meal]:
    if week:
        rows = conn.execute(
            f"SELECT * FROM meals WHERE week_start = ? "
            f"ORDER BY CASE day {_DAY_CASE} ELSE 7 END, id",
            (week,),
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT * FROM meals ORDER BY CASE day {_DAY_CASE} ELSE 7 END, id"
        ).fetchall()
    return [_row_to_meal(row) for row in rows]


def update_meal(
    conn: sqlite3.Connection, meal_id: int, meal: MealCreate
) -> Meal | None:
    week = meal.week_start or current_week_start()
    cursor = conn.execute(
        "UPDATE meals SET name = ?, day = ?, meal_type = ?, ingredients = ?, week_start = ?, image_url = ? "
        "WHERE id = ?",
        (
            meal.name,
            meal.day,
            meal.meal_type,
            meal.ingredients or "",
            week,
            meal.image_url or "",
            meal_id,
        ),
    )
    conn.commit()
    if cursor.rowcount == 0:
        return None
    row = conn.execute("SELECT * FROM meals WHERE id = ?", (meal_id,)).fetchone()
    return _row_to_meal(row)


def delete_meal(conn: sqlite3.Connection, meal_id: int) -> bool:
    cursor = conn.execute("DELETE FROM meals WHERE id = ?", (meal_id,))
    conn.commit()
    return cursor.rowcount > 0


def delete_meals_by_day(conn: sqlite3.Connection, day: str, week_start: str) -> int:
    """Delete all meals for a given day and week."""
    cursor = conn.execute(
        "DELETE FROM meals WHERE day = ? AND week_start = ?",
        (day, week_start),
    )
    conn.commit()
    return cursor.rowcount


def clear_all_meals(conn: sqlite3.Connection) -> int:
    # Intended for testing/demo use only — deletes all meals from the database
    cursor = conn.execute("DELETE FROM meals")
    conn.commit()
    return cursor.rowcount


def get_meal_templates(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """Return distinct meal name+ingredients, ordered by usage frequency."""
    rows = conn.execute(
        "SELECT name, ingredients, COUNT(*) as freq "
        "FROM meals GROUP BY LOWER(name), LOWER(ingredients) "
        "ORDER BY freq DESC, MAX(id) DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [{"name": row["name"], "ingredients": row["ingredients"]} for row in rows]


def add_shopping_extra(conn: sqlite3.Connection, name: str) -> dict:
    cursor = conn.execute("INSERT INTO shopping_extras (name) VALUES (?)", (name,))
    conn.commit()
    return {"id": cursor.lastrowid, "name": name}


def list_shopping_extras(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT id, name FROM shopping_extras ORDER BY id").fetchall()
    return [{"id": row["id"], "name": row["name"]} for row in rows]


def delete_shopping_extra(conn: sqlite3.Connection, extra_id: int) -> bool:
    cursor = conn.execute("DELETE FROM shopping_extras WHERE id = ?", (extra_id,))
    conn.commit()
    return cursor.rowcount > 0


def copy_meals_from_week(
    conn: sqlite3.Connection, source_week: str, target_week: str
) -> list[Meal]:
    """Copy all meals from source_week to target_week, skipping duplicates."""
    source_meals = conn.execute(
        f"SELECT name, day, meal_type, ingredients, image_url FROM meals WHERE week_start = ? "
        f"ORDER BY CASE day {_DAY_CASE} ELSE 7 END, id",
        (source_week,),
    ).fetchall()
    copied = []
    for row in source_meals:
        # Skip if an identical meal already exists in the target week
        existing = conn.execute(
            "SELECT 1 FROM meals WHERE LOWER(name) = LOWER(?) AND day = ? "
            "AND meal_type = ? AND week_start = ? LIMIT 1",
            (row["name"], row["day"], row["meal_type"], target_week),
        ).fetchone()
        if existing:
            continue
        cursor = conn.execute(
            "INSERT INTO meals (name, day, meal_type, ingredients, week_start, image_url) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                row["name"],
                row["day"],
                row["meal_type"],
                row["ingredients"],
                target_week,
                row["image_url"] if "image_url" in row.keys() else "",
            ),
        )
        new_row = conn.execute(
            "SELECT * FROM meals WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        copied.append(_row_to_meal(new_row))
    conn.commit()
    return copied


_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Produce": [
        "lettuce",
        "tomato",
        "onion",
        "garlic",
        "pepper",
        "carrot",
        "potato",
        "broccoli",
        "spinach",
        "kale",
        "cucumber",
        "celery",
        "mushroom",
        "avocado",
        "zucchini",
        "squash",
        "corn",
        "peas",
        "beans",
        "lemon",
        "lime",
        "apple",
        "banana",
        "orange",
        "berry",
        "berries",
        "grape",
        "mango",
        "pineapple",
        "melon",
        "peach",
        "pear",
        "plum",
        "cherry",
        "ginger",
        "cilantro",
        "parsley",
        "basil",
        "mint",
        "dill",
        "thyme",
        "rosemary",
        "scallion",
        "shallot",
        "leek",
        "cabbage",
        "cauliflower",
        "asparagus",
        "artichoke",
        "radish",
        "beet",
        "turnip",
        "eggplant",
        "jalapeño",
        "serrano",
        "habanero",
        "poblano",
        "arugula",
        "chard",
        "bok choy",
        "fennel",
        "okra",
        "sweet potato",
        "yam",
    ],
    "Dairy": [
        "milk",
        "cheese",
        "yogurt",
        "butter",
        "cream",
        "sour cream",
        "cream cheese",
        "mozzarella",
        "cheddar",
        "parmesan",
        "feta",
        "ricotta",
        "gouda",
        "brie",
        "cottage cheese",
        "whipping cream",
        "half and half",
        "egg",
        "eggs",
    ],
    "Protein": [
        "chicken",
        "beef",
        "pork",
        "turkey",
        "salmon",
        "tuna",
        "shrimp",
        "fish",
        "lamb",
        "bacon",
        "sausage",
        "ham",
        "steak",
        "ground beef",
        "ground turkey",
        "tofu",
        "tempeh",
        "seitan",
        "cod",
        "tilapia",
        "crab",
        "lobster",
        "scallop",
        "mussels",
        "clams",
        "anchovy",
        "prosciutto",
        "salami",
        "pepperoni",
    ],
    "Bakery": [
        "bread",
        "tortilla",
        "pita",
        "bun",
        "roll",
        "bagel",
        "croissant",
        "naan",
        "flatbread",
        "english muffin",
        "wrap",
    ],
    "Pantry": [
        "rice",
        "pasta",
        "noodle",
        "flour",
        "sugar",
        "salt",
        "oil",
        "vinegar",
        "soy sauce",
        "sauce",
        "broth",
        "stock",
        "can",
        "canned",
        "dried",
        "lentil",
        "chickpea",
        "quinoa",
        "oat",
        "cereal",
        "honey",
        "maple syrup",
        "peanut butter",
        "almond butter",
        "jam",
        "jelly",
        "ketchup",
        "mustard",
        "mayo",
        "mayonnaise",
        "salsa",
        "hot sauce",
        "spice",
        "cumin",
        "paprika",
        "cinnamon",
        "nutmeg",
        "oregano",
        "chili powder",
        "curry",
        "turmeric",
        "vanilla",
        "cocoa",
        "chocolate",
        "baking powder",
        "baking soda",
        "yeast",
        "cornstarch",
        "breadcrumb",
        "panko",
        "coconut milk",
        "tomato paste",
        "tomato sauce",
    ],
    "Frozen": [
        "frozen",
        "ice cream",
        "pizza",
        "frozen vegetable",
        "frozen fruit",
    ],
    "Beverages": [
        "juice",
        "soda",
        "water",
        "coffee",
        "tea",
        "wine",
        "beer",
    ],
}


def categorize_ingredient(name: str) -> str:
    """Categorize an ingredient by matching against keyword lists."""
    lower = name.lower()
    for category, keywords in _CATEGORY_KEYWORDS.items():
        for keyword in keywords:
            if keyword in lower:
                return category
    return "Other"


_QTY_AGGREGATE_RE = re.compile(r"^(\d+(?:\.\d+)?(?:\s*/\s*\d+)?)\s*(.*)$")


def _aggregate_quantities(quantities: list[str]) -> str:
    """Aggregate a list of quantity strings into a combined quantity.

    If all quantities share the same unit, sums the amounts.
    Otherwise, joins them with " + ".
    """
    if not quantities:
        return ""
    if len(quantities) == 1:
        return quantities[0]

    # Try to parse and group by unit
    parsed: list[tuple[float, str]] = []
    for q in quantities:
        m = _QTY_AGGREGATE_RE.match(q.strip())
        if m:
            try:
                amount = float(m.group(1).replace(" ", ""))
            except ValueError:
                return " + ".join(quantities)
            unit = m.group(2).strip().lower()
            parsed.append((amount, unit))
        else:
            # Unparseable quantity — fall back to concatenation
            return " + ".join(quantities)

    # Check if all units match
    units = {u for _, u in parsed}
    if len(units) == 1:
        total = sum(a for a, _ in parsed)
        unit = parsed[0][1]
        # Format as integer if whole number
        amount_str = str(int(total)) if total == int(total) else str(total)
        return f"{amount_str} {unit}".strip()

    return " + ".join(quantities)


def get_shopping_list(conn: sqlite3.Connection, week: str | None = None) -> list[dict]:
    """Return shopping list items with name, optional quantity, and source meals."""
    if week:
        rows = conn.execute(
            "SELECT name, ingredients FROM meals WHERE week_start = ?", (week,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT name, ingredients FROM meals").fetchall()
    seen: dict[str, dict] = {}  # normalized_name -> {name, quantities, meals}
    for row in rows:
        meal_name = row["name"]
        raw = row["ingredients"] or ""
        for ingredient in raw.split(","):
            stripped = ingredient.strip()
            if not stripped:
                continue
            name, qty = parse_ingredient(stripped)
            normalized = name.lower()
            if normalized not in seen:
                seen[normalized] = {
                    "name": name.title(),
                    "quantities": [qty] if qty else [],
                    "meals": [meal_name],
                    "category": categorize_ingredient(name),
                }
            else:
                if qty:
                    seen[normalized]["quantities"].append(qty)
                if meal_name not in seen[normalized]["meals"]:
                    seen[normalized]["meals"].append(meal_name)

    # Aggregate quantities into a single string
    result = []
    for entry in seen.values():
        result.append(
            {
                "name": entry["name"],
                "quantity": _aggregate_quantities(entry["quantities"]),
                "meals": entry["meals"],
                "category": entry["category"],
            }
        )
    return sorted(result, key=lambda x: x["name"])

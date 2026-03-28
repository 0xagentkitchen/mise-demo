from datetime import date
from typing import Optional

from pydantic import BaseModel, field_validator


def validate_week_start_value(value: str) -> str:
    """Validate that a week_start string is a valid ISO date falling on a Monday."""
    if not value:
        return value
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"Invalid date format '{value}': expected YYYY-MM-DD")
    if d.weekday() != 0:
        raise ValueError(f"'{value}' is not a Monday — week_start must be a Monday")
    return value


class MealCreate(BaseModel):
    name: str
    day: str
    meal_type: str
    ingredients: Optional[str] = ""
    week_start: Optional[str] = ""
    image_url: Optional[str] = ""

    @field_validator("week_start")
    @classmethod
    def check_week_start(cls, v: str | None) -> str:
        if not v:
            return v or ""
        return validate_week_start_value(v)


class Meal(MealCreate):
    id: int

    model_config = {"from_attributes": True}


class ShoppingItem(BaseModel):
    name: str
    quantity: str = ""
    meals: list[str] = []
    category: str = "Other"


class ShoppingExtra(BaseModel):
    id: int
    name: str


class ShoppingExtraCreate(BaseModel):
    name: str


class ShoppingList(BaseModel):
    items: list[ShoppingItem]
    extras: list[ShoppingExtra] = []

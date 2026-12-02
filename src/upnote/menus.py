"""
Canteen menus from the `PageMenus` page (onglet 10).

One call returns the days around the requested date: each day has meals
("G" 0 = lunch, 1 = dinner), each meal its courses ("G": 0 starter, 1 main,
2 side dish, 4 dessert, 5 cheese), each course its dishes
with their food labels (organic, homemade...) and allergens.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from .session import PronoteSession

FETCH_FUNCTION = "PageMenus"
TAB = 10

MEALS = {0: "midi", 1: "soir"}
COURSES = {0: "Entrée", 1: "Plat", 2: "Accompagnement", 4: "Dessert", 5: "Fromage"}


@dataclass(frozen=True)
class Dish:
    name: str
    labels: list[str] = field(default_factory=list)
    allergens: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Course:
    name: str
    dishes: list[Dish]


@dataclass(frozen=True)
class Meal:
    kind: str
    courses: list[Course]


@dataclass(frozen=True)
class MenuDay:
    day: date
    meals: list[Meal]


def _items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict) and "V" in value:
        value = value["V"]
    return [item for item in value or [] if isinstance(item, dict)]


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _dish(raw: dict[str, Any]) -> Dish:
    return Dish(
        name=raw.get("label", ""),
        labels=[item["label"] for item in _items(raw.get("listeLabelsAlimentaires")) if item.get("label")],
        allergens=[item["label"] for item in _items(raw.get("listeAllergenesAlimentaire")) if item.get("label")],
    )


def _meal(raw: dict[str, Any]) -> Meal:
    courses = [
        Course(
            name=COURSES.get(course.get("G"), "Autre"), dishes=[_dish(item) for item in _items(course.get("ListeAliments"))]
        )
        for course in _items(raw.get("ListePlats"))
    ]
    return Meal(kind=MEALS.get(raw.get("G"), "midi"), courses=[course for course in courses if course.dishes])


def parse_menus(data: dict[str, Any]) -> list[MenuDay]:
    days = []
    for raw in _items(data.get("ListeJours")):
        day = _day(raw.get("Date"))
        if day is None:
            continue
        meals = [meal for meal in (_meal(item) for item in _items(raw.get("ListeRepas"))) if meal.courses]
        if meals:
            days.append(MenuDay(day=day, meals=meals))
    return sorted(days, key=lambda menu: menu.day)


def get_menus(session: PronoteSession, day: date) -> list[MenuDay]:
    data = session.post(
        FETCH_FUNCTION,
        {"date": {"_T": 7, "V": day.strftime("%d/%m/%Y 0:0:0")}},
        signature={"onglet": TAB},
    )
    return parse_menus(data)

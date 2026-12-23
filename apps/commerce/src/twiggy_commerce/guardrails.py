"""Rules shared by cart writes, order preview and checkout."""

from typing import Never

from fastapi import HTTPException

from .models import Diet, Dish, Restaurant, User, VegType

RECONFIRM_ABOVE = 2000
ALLOWED_TYPES: dict[Diet, tuple[VegType, ...]] = {
    "veg": ("veg",),
    "jain": ("veg",),
    "eggetarian": ("veg", "egg"),
    "nonveg": ("veg", "egg", "nonveg"),
}

# The v1 catalog labels only these seven allergens.
CATALOG_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
ALIASES = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nuts": "tree_nut",
    "eggs": "egg",
    "milk": "dairy",
    "soya": "soy",
}


def reject(code: str, message: str) -> Never:
    raise HTTPException(409, detail={"code": code, "message": message})


def allergen_tags(labels: list[str]) -> set[str]:
    tags = set()
    for label in labels:
        key = "_".join(label.casefold().replace("-", " ").split())
        if key in {"nut", "nuts"}:
            tags.update(("peanut", "tree_nut"))
        else:
            tags.add(ALIASES.get(key, key))
    return tags


def check_dish(user: User, dish: Dish, restaurant: Restaurant) -> None:
    if not restaurant.is_open:
        reject("restaurant_closed", "This restaurant is closed.")
    if dish.veg_type not in ALLOWED_TYPES[user.diet] or (
        user.diet == "jain" and not dish.jain_friendly
    ):
        reject("diet_conflict", f"{dish.id} conflicts with your {user.diet} diet.")

    avoid = allergen_tags(user.allergens)
    contains = allergen_tags(dish.allergens)
    if dish.veg_type == "egg":
        contains.add("egg")
    conflict = avoid & contains
    if conflict:
        reject("allergen_conflict", f"{dish.id} contains {', '.join(sorted(conflict))}.")
    if avoid - CATALOG_ALLERGENS:
        reject("unsupported_allergen", "The catalog cannot verify all your allergen restrictions.")

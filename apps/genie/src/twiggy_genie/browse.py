"""Resolve simple dietary and cuisine browsing without a model round trip."""

import re

from twiggy_commerce.guardrails import allergen_tags

CUISINES = (
    "South Indian",
    "North Indian",
    "Chinese",
    "Street Food",
    "Healthy",
    "Seafood",
    "Desserts",
    "Biryani",
)
FOOD_WORDS = {"food", "meal", "lunch", "dinner", "breakfast", "snack", "dessert", "desserts"}
DIETS = {"vegetarian": "veg", "veg": "veg", "jain": "jain", "eggetarian": "eggetarian"}


def browse_filters(msg, profile, limit):
    """Only claim simple browsing requests. Leave names, quantities and edits to planning."""
    words = set(re.findall(r"\w+", msg))
    if not words & FOOD_WORDS:
        return None
    cuisine = next((c for c in CUISINES if c.lower().removesuffix("s") in msg), None)
    diet = next((d for key, d in DIETS.items() if key in words), None)
    if not (diet or cuisine or limit is not None):
        return None
    if diet and diet != profile.get("diet"):
        return None
    allowed = (
        FOOD_WORDS
        | set(DIETS)
        | set(
            "a an the show me find some for please want i am allergic to no without free under "
            "below up at most budget of in".split()
        )
    )
    if cuisine:
        allowed.update(cuisine.lower().split())
    for label in profile.get("allergens", []):
        allowed.update(label.split("_"))
    if {w for w in words - allowed if not (limit is not None and w.isdigit())}:
        return None
    args = {"diet": profile["diet"], "is_open": True}
    if cuisine:
        args["cuisine"] = cuisine
    if limit is not None:
        args["max_price"] = limit
    return args


def safe_dishes(dishes, profile):
    avoid = allergen_tags(profile.get("allergens", []))
    return [
        d
        for d in dishes
        if not (avoid & allergen_tags(d["allergens"]))
        and not ("egg" in avoid and d.get("veg_type") == "egg")
    ]


async def browse(invoke, filters):
    result, error = await invoke("search_restaurants", filters)
    if error:
        return None, error
    for row in result["restaurants"][:5]:
        menu, error = await invoke("get_menu", {"restaurant_id": row["id"]})
        if error:
            return None, error
        if menu["dishes"]:
            return menu, None
    return (
        None,
        "I found no matching dishes in the open restaurants I checked. Try another cuisine?",
    )

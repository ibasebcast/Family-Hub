"""Optional recipe discovery using TheMealDB's documented JSON endpoints.

Development builds use the provider's documented test key. TheMealDB requires
a paid supporter key for publishing a production app, so this adapter must be
reviewed before a public/stable release. No arbitrary URLs can be fetched:
the host and endpoint are hard-coded, preventing SSRF via recipe searches.
"""

import asyncio
from fractions import Fraction
from aiohttp import ClientError
import re

from homeassistant.helpers.aiohttp_client import async_get_clientsession

_BASE = "https://www.themealdb.com/api/json/v1/1"
_MEASURE = re.compile(
    r"^\s*(?P<number>\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|[½¼¾])\s*"
    r"(?P<unit>.*)\s*$",
    re.IGNORECASE,
)
_FRACTIONS = {"½": "1/2", "¼": "1/4", "¾": "3/4"}
_UNITS = {
    "": "item", "cup": "cup", "cups": "cup",
    "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp",
    "tbsp": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "g": "g", "gram": "g", "grams": "g",
    "kg": "kg", "ml": "ml", "l": "l",
    "oz": "oz", "ounce": "oz", "ounces": "oz",
    "lb": "lb", "lbs": "lb", "pound": "lb",
    "piece": "item", "pieces": "item", "whole": "item",
}


async def _query(hass, endpoint, params):
    """Fetch from a fixed provider only; never from a user-controlled URL."""
    client = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(12):
            async with client.get(
                f"{_BASE}/{endpoint}", params=params,
                headers={"Accept": "application/json"},
            ) as response:
                response.raise_for_status()
                result = await response.json(content_type=None)
    except (OSError, ClientError, asyncio.TimeoutError, ValueError) as exc:
        raise ValueError("Recipe service is currently unavailable") from exc
    if not isinstance(result, dict):
        raise ValueError("Recipe provider returned invalid data")
    return result.get("meals") or []


def _parse_measure(text):
    """Parse common amounts, preserving unsupported measures as notes.

    A nonnumeric measurement is never automatically subtracted from pantry.
    """
    raw = (text or "").strip()
    match = _MEASURE.match(raw)
    if not match:
        return 1.0, "item", raw, bool(raw)
    parts = match.group("number").split()
    try:
        amount = sum(float(Fraction(_FRACTIONS.get(x, x))) for x in parts)
    except (ValueError, ZeroDivisionError):
        return 1.0, "item", raw, True
    unit_text = match.group("unit").strip().lower().rstrip(".")
    # "2 large" or "1 handful" is not an exact known amount/unit.
    if unit_text not in _UNITS:
        return 1.0, "item", raw, True
    return amount, _UNITS[unit_text], "", False


def _normalize_meal(meal):
    """Convert provider fields to Family Hub's owned recipe schema."""
    if not isinstance(meal, dict) or not str(meal.get("idMeal", "")).isdigit():
        raise ValueError("Invalid recipe provider response")
    ingredients = []
    for index in range(1, 21):
        name = (meal.get(f"strIngredient{index}") or "").strip()
        if not name:
            continue
        quantity, unit, note, uncertain = _parse_measure(
            meal.get(f"strMeasure{index}")
        )
        record = {"name": name, "amount": quantity, "unit": unit}
        if uncertain:
            record.update({"note": note, "uncertain": True})
        ingredients.append(record)
    if not ingredients:
        raise ValueError("Recipe has no usable ingredients")
    meal_id = str(meal["idMeal"])
    link = (meal.get("strSource") or "").strip()
    if not link.startswith(("https://", "http://")):
        link = f"https://www.themealdb.com/meal/{meal_id}"
    return {
        "title": str(meal.get("strMeal", "")).strip(),
        "servings": 4,  # Provider does not specify servings. Editable after import.
        "ingredients": ingredients,
        "instructions": str(meal.get("strInstructions") or ""),
        "source_url": link,
        "source_provider": "themealdb",
    }


async def search_recipes(hass, query):
    """Search the provider live without storing its results in HA storage."""
    if not isinstance(query, str) or not 2 <= len(query.strip()) <= 100:
        raise ValueError("Enter at least two characters to search recipes")
    meals = await _query(hass, "search.php", {"s": query.strip()})
    return [
        {
            "id": str(meal.get("idMeal")),
            "title": str(meal.get("strMeal") or ""),
            "category": str(meal.get("strCategory") or ""),
            "area": str(meal.get("strArea") or ""),
            "image": str(meal.get("strMealThumb") or ""),
            "provider": "TheMealDB",
        }
        for meal in meals[:30] if str(meal.get("idMeal") or "").isdigit()
    ]


# Curated protein choices use provider-supported categories and single-
# ingredient filters. Category options keep broad staples useful, whereas
# shrimp, tofu, eggs etc. are searched by ingredient. Multiple ingredient
# aliases are deduplicated by the provider's stable meal ID.
PROTEIN_OPTIONS = {
    "chicken": {"label": "Chicken", "filters": [("c", "Chicken")]},
    "beef": {"label": "Beef", "filters": [("c", "Beef")]},
    "pork": {"label": "Pork", "filters": [("c", "Pork")]},
    "turkey": {"label": "Turkey", "filters": [("i", "Turkey")]},
    "fish": {"label": "Fish & seafood", "filters": [("c", "Seafood")]},
    "shrimp": {"label": "Shrimp / prawns", "filters": [
        ("i", "Shrimp"), ("i", "Prawns"),
    ]},
    "salmon": {"label": "Salmon", "filters": [("i", "Salmon")]},
    "lamb": {"label": "Lamb", "filters": [("c", "Lamb")]},
    "tofu": {"label": "Tofu", "filters": [("i", "Tofu")]},
    "eggs": {"label": "Eggs", "filters": [("i", "Eggs"), ("i", "Egg")]},
    "beans": {"label": "Beans & chickpeas", "filters": [
        ("i", "Black Beans"), ("i", "Kidney Beans"), ("i", "Chickpeas"),
    ]},
}


async def browse_recipes_by_protein(hass, protein, also_include=""):
    """Return recipes for a main protein without guessing from meal titles.

    TheMealDB's category and main-ingredient endpoints return concise meal
    summaries, rather than the richer search.php response. Search terms and
    remote endpoints are server-controlled so user input cannot trigger
    arbitrary requests. No result implies no provider matches, not a broken
    recipe book.
    """
    if not isinstance(protein, str) or protein not in PROTEIN_OPTIONS:
        raise ValueError("Choose a supported main protein")
    if not isinstance(also_include, str) or len(also_include) > 70:
        raise ValueError("Additional ingredient must be at most 70 characters")
    ingredient = " ".join(also_include.strip().split())
    if ingredient and not re.fullmatch(r"[\w '’\-]+", ingredient, flags=re.UNICODE):
        raise ValueError("Additional ingredient contains unsupported characters")
    selection = PROTEIN_OPTIONS[protein]
    responses = await asyncio.gather(*(
        _query(hass, "filter.php", {field: value})
        for field, value in selection["filters"]
    ))
    unique = {}
    for meals in responses:
        for meal in meals:
            meal_id = str(meal.get("idMeal", ""))
            if not meal_id.isdigit() or meal_id in unique:
                continue
            unique[meal_id] = {
                "id": meal_id,
                "title": str(meal.get("strMeal") or ""),
                "category": selection["label"],
                "area": "",
                "image": str(meal.get("strMealThumb") or ""),
                "provider": "TheMealDB",
            }
    if ingredient:
        # V1 cannot filter two ingredients in one request. Intersect the
        # provider's single-ingredient matches by stable ID instead.
        # This remains provider-grounded and makes Chicken + Rice possible.
        combined = await _query(
            hass, "filter.php", {"i": ingredient.replace(" ", "_")}
        )
        matching = {str(meal.get("idMeal")) for meal in combined}
        unique = {
            meal_id: meal for meal_id, meal in unique.items()
            if meal_id in matching
        }
    return sorted(unique.values(), key=lambda meal: meal["title"].casefold())[:60]


async def lookup_recipe(hass, provider_id):
    if not isinstance(provider_id, str) or not provider_id.isdigit():
        raise ValueError("Invalid recipe ID")
    meals = await _query(hass, "lookup.php", {"i": provider_id})
    matched = next(
        (meal for meal in meals if str(meal.get("idMeal")) == provider_id), None
    )
    if matched is None:
        raise ValueError("Recipe was not found")
    return _normalize_meal(matched)

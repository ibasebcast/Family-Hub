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
    r"^\s*(?P<number>\d+(?:\.\d+)?(?:\s+\d+/\d+)?|\d+/\d+|[½¼¾])\s*"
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

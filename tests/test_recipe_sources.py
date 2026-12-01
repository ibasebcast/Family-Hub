"""Recipe catalog uses provider's fixed API, preserves unusual measurements."""

from unittest.mock import AsyncMock

import pytest

from custom_components.family_hub import recipe_sources


def sample_meal():
    return {
        "idMeal": "12345", "strMeal": "Generic dinner",
        "strCategory": "Vegetarian", "strArea": "International",
        "strMealThumb": "https://www.themealdb.com/images/media/meals/generic.jpg",
        "strSource": "", "strInstructions": "Cook ingredients.",
        "strIngredient1": "Flour", "strMeasure1": "1/2 cup",
        "strIngredient2": "Water", "strMeasure2": "1 1/2 cups",
        "strIngredient3": "Salt", "strMeasure3": "to taste",
        "strIngredient4": "", "strMeasure4": "",
    }


def test_mealdb_normalization_keeps_unmeasured_items_as_uncertain():
    meal = recipe_sources._normalize_meal(sample_meal())
    assert meal["source_provider"] == "themealdb"
    assert meal["source_url"].startswith("https://www.themealdb.com/")
    assert meal["ingredients"][0] == {
        "name": "Flour", "amount": 0.5, "unit": "cup"
    }
    assert meal["ingredients"][1] == {
        "name": "Water", "amount": 1.5, "unit": "cup"
    }
    assert meal["ingredients"][2]["uncertain"] is True
    assert meal["ingredients"][2]["note"] == "to taste"
    assert meal["instructions"] == "Cook ingredients."


def test_external_source_link_keeps_provider_attribution():
    meal = sample_meal()
    meal["strSource"] = "https://example.org/recipe"
    result = recipe_sources._normalize_meal(meal)
    assert result["source_url"] == "https://example.org/recipe"


@pytest.mark.asyncio
async def test_search_only_returns_provider_summaries(monkeypatch):
    async_query = AsyncMock(return_value=[sample_meal()])
    monkeypatch.setattr(recipe_sources, "_query", async_query)
    found = await recipe_sources.search_recipes(None, "generic")
    assert found[0]["id"] == "12345"
    assert found[0]["title"] == "Generic dinner"
    assert found[0]["provider"] == "TheMealDB"
    assert "strInstructions" not in str(found)
    assert async_query.await_args.args[1] == "search.php"
    with pytest.raises(ValueError):
        await recipe_sources.search_recipes(None, "x")


@pytest.mark.asyncio
async def test_import_looks_up_specific_numeric_recipe_id(monkeypatch):
    async_query = AsyncMock(return_value=[sample_meal()])
    monkeypatch.setattr(recipe_sources, "_query", async_query)
    recipe = await recipe_sources.lookup_recipe(None, "12345")
    assert recipe["title"] == "Generic dinner"
    assert async_query.await_args.args[1] == "lookup.php"
    with pytest.raises(ValueError):
        await recipe_sources.lookup_recipe(None, "https://127.0.0.1/admin")
    with pytest.raises(ValueError, match="not found"):
        await recipe_sources.lookup_recipe(None, "99999")


def test_measure_parser_is_conservative_for_unknown_ingredients():
    assert recipe_sources._parse_measure("2 tbsp") == (2, "tbsp", "", False)
    assert recipe_sources._parse_measure("1 1/2 cups") == (1.5, "cup", "", False)
    assert recipe_sources._parse_measure("to taste") == (1, "item", "to taste", True)
    assert recipe_sources._parse_measure("a handful") == (
        1, "item", "a handful", True
    )
    assert recipe_sources._parse_measure("2 large") == (1, "item", "2 large", True)

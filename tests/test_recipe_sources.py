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


@pytest.mark.asyncio
async def test_main_protein_uses_provider_category_filter_for_staples(monkeypatch):
    """Chicken and beef should browse dishes, not guess from recipe titles."""
    async_query = AsyncMock(return_value=[{
        "idMeal": "12345", "strMeal": "Generic stew",
        "strMealThumb": "https://www.themealdb.com/images/media/meals/test.jpg",
    }])
    monkeypatch.setattr(recipe_sources, "_query", async_query)

    result = await recipe_sources.browse_recipes_by_protein(None, "chicken")
    assert len(result) == 1
    assert result[0]["title"] == "Generic stew"
    assert result[0]["category"] == "Chicken"
    assert result[0]["provider"] == "TheMealDB"
    assert result[0]["id"] == "12345"
    assert result[0]["image"].startswith("https://")
    assert async_query.await_args.args[1] == "filter.php"
    assert async_query.await_args.args[2] == {"c": "Chicken"}

    await recipe_sources.browse_recipes_by_protein(None, "beef")
    assert async_query.await_args.args[2] == {"c": "Beef"}


@pytest.mark.asyncio
async def test_protein_ingredient_aliases_deduplicate_provider_meal_ids(monkeypatch):
    """Shrimp and prawns can refer to the same dish, shown only once."""
    calls = []

    async def fetch(hass, endpoint, params):
        calls.append((endpoint, params))
        if params == {"i": "Shrimp"}:
            return [
                {"idMeal": "100", "strMeal": "Shrimp dinner"},
                {"idMeal": "200", "strMeal": "A shared dish"},
            ]
        return [
            {"idMeal": "200", "strMeal": "A shared dish"},
            {"idMeal": "300", "strMeal": "Prawn dinner"},
        ]

    monkeypatch.setattr(recipe_sources, "_query", fetch)
    result = await recipe_sources.browse_recipes_by_protein(None, "shrimp")
    assert {item["id"] for item in result} == {"100", "200", "300"}
    assert len(result) == 3
    assert all(item["category"] == "Shrimp / prawns" for item in result)
    assert calls == [
        ("filter.php", {"i": "Shrimp"}),
        ("filter.php", {"i": "Prawns"}),
    ]


@pytest.mark.asyncio
async def test_specific_proteins_use_ingredient_not_fuzzy_title_matching(monkeypatch):
    async_query = AsyncMock(return_value=[
        {"idMeal": "321", "strMeal": "Generic recipe"}
    ])
    monkeypatch.setattr(recipe_sources, "_query", async_query)
    for protein, expected in (
        ("turkey", {"i": "Turkey"}),
        ("tofu", {"i": "Tofu"}),
        ("salmon", {"i": "Salmon"}),
    ):
        await recipe_sources.browse_recipes_by_protein(None, protein)
        assert async_query.await_args.args[2] == expected


@pytest.mark.asyncio
async def test_invalid_protein_is_rejected_before_any_provider_request(monkeypatch):
    async_query = AsyncMock()
    monkeypatch.setattr(recipe_sources, "_query", async_query)
    for invalid in ("", "icecream", "https://localhost", None, "CHICKEN"):
        with pytest.raises(ValueError, match="main protein"):
            await recipe_sources.browse_recipes_by_protein(None, invalid)
    async_query.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_provider_matches_is_an_empty_list_not_an_error(monkeypatch):
    monkeypatch.setattr(recipe_sources, "_query", AsyncMock(return_value=[]))
    assert await recipe_sources.browse_recipes_by_protein(None, "tofu") == []


@pytest.mark.asyncio
async def test_chicken_plus_rice_uses_free_single_ingredient_intersection(monkeypatch):
    requests = []
    async def fake_query(hass, endpoint, params):
        requests.append((endpoint, params))
        if params == {"c": "Chicken"}:
            return [
                {"idMeal":"101","strMeal":"Chicken rice dish"},
                {"idMeal":"102","strMeal":"Chicken roast"},
            ]
        if params == {"i": "Rice"}:
            return [
                {"idMeal":"101","strMeal":"Chicken rice dish"},
                {"idMeal":"103","strMeal":"Rice bowl"},
            ]
        return []
    monkeypatch.setattr(recipe_sources,"_query",fake_query)
    found=await recipe_sources.browse_recipes_by_protein(None,"chicken"," Rice ")
    assert [meal["id"] for meal in found] == ["101"]
    assert requests == [
        ("filter.php",{"c":"Chicken"}),("filter.php",{"i":"Rice"})
    ]


@pytest.mark.asyncio
async def test_search_with_typed_multiword_pantry_ingredient(monkeypatch):
    requests=[]
    async def fake_query(hass, endpoint, params):
        requests.append(params)
        return [{"idMeal":"20","strMeal":"Generic meal"}]
    monkeypatch.setattr(recipe_sources,"_query",fake_query)
    found=await recipe_sources.browse_recipes_by_protein(
        None,"turkey","  Brown   Rice  "
    )
    assert len(found) == 1
    assert requests == [{"i":"Turkey"},{"i":"Brown_Rice"}]


@pytest.mark.asyncio
async def test_additional_ingredient_rejects_invalid_urls_and_long_search(monkeypatch):
    async_query=AsyncMock()
    monkeypatch.setattr(recipe_sources,"_query",async_query)
    for bad in ("https://localhost/admin","!"*100, 15):
        with pytest.raises(ValueError,match="Additional ingredient"):
            await recipe_sources.browse_recipes_by_protein(None,"chicken",bad)
    async_query.assert_not_awaited()

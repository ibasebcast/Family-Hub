"""Recipe/pantry behavior, quantity math and duplicate-proof grocery generation."""

from copy import deepcopy

import pytest

from custom_components.family_hub.recipes import (
    add_recipe, edit_recipe, remove_recipe,
    set_pantry_item, remove_pantry_item, recipe_checklist,
    add_recipe_missing_to_shopping, plan_recipe_meal,
    set_shopping_purchased,
)
from custom_components.family_hub.storage import empty_household


def recipe_data(ingredients=None, servings=4):
    data = empty_household()
    data = add_recipe(
        data, title="Generic dinner", servings=servings,
        ingredients=ingredients or [
            {"name": "Milk", "amount": 2, "unit": "cup"},
            {"name": "Flour", "amount": 200, "unit": "g"},
        ],
    )
    return data, data["recipes"][0]["id"]


def test_pantry_upsert_and_delete_keep_input_untouched():
    data = empty_household()
    updated = set_pantry_item(data, name=" Milk ", quantity=1.5, unit="cups")
    assert data["pantry"] == []
    assert updated["pantry"][0]["name"] == "Milk"
    assert updated["pantry"][0]["quantity"] == 1.5
    assert updated["pantry"][0]["unit"] == "cup"
    item_id = updated["pantry"][0]["id"]
    replaced = set_pantry_item(updated, name="milk", quantity=0, unit="cup")
    assert len(replaced["pantry"]) == 1
    assert replaced["pantry"][0]["id"] == item_id
    assert replaced["pantry"][0]["quantity"] == 0
    removed = remove_pantry_item(replaced, item_id=item_id)
    assert removed["pantry"] == []
    assert updated["pantry"][0]["quantity"] == 1.5


def test_recipe_can_scale_and_subtract_only_compatible_units():
    data, recipe_id = recipe_data()
    data = set_pantry_item(data, name="Milk", quantity=16, unit="tbsp")
    data = set_pantry_item(data, name="Flour", quantity=1, unit="cup")
    rows = recipe_checklist(data, recipe_id=recipe_id, servings=4)
    assert rows[0]["required"] == 2
    # 16 tablespoons is one US cup. One is still needed.
    assert rows[0]["in_pantry"] == pytest.approx(1)
    assert rows[0]["missing"] == pytest.approx(1)
    # A cup of flour cannot be compared to grams without its density.
    assert rows[1]["missing"] == 200
    half = recipe_checklist(data, recipe_id=recipe_id, servings=2)
    assert half[0]["required"] == 1
    assert half[0]["missing"] == pytest.approx(0)
    assert half[1]["required"] == 100


def test_quick_have_override_is_not_a_pantry_mutation():
    data, recipe_id = recipe_data()
    snapshot = deepcopy(data)
    rows = recipe_checklist(data, recipe_id=recipe_id, servings=4,
                            overrides={"0": True, "1": False})
    assert rows[0]["have"] is True
    assert rows[0]["missing"] == 0
    assert rows[1]["have"] is False
    assert rows[1]["missing"] == 200
    assert data == snapshot
    with pytest.raises(ValueError, match="override"):
        recipe_checklist(data, recipe_id=recipe_id, servings=4,
                         overrides={"0": "yes"})


def test_duplicate_ingredients_allocate_stock_only_once():
    data, recipe_id = recipe_data([
        {"name": "Milk", "amount": 1, "unit": "cup"},
        {"name": "Milk", "amount": 1, "unit": "cup"},
    ])
    data = set_pantry_item(data, name="Milk", quantity=1, unit="cup")
    rows = recipe_checklist(data, recipe_id=recipe_id, servings=4)
    assert [x["missing"] for x in rows] == [0, 1]


def test_missing_ingredients_merge_without_duplicate_button_presses():
    data, recipe_id = recipe_data([
        {"name": "Milk", "amount": 2, "unit": "cup"},
        {"name": "Butter", "amount": 3, "unit": "tbsp"},
    ])
    data = set_pantry_item(data, name="Milk", quantity=1, unit="cup")
    data = add_recipe_missing_to_shopping(
        data, recipe_id=recipe_id, servings=4, overrides={"1": True}
    )
    assert len(data["shopping"]) == 1
    assert data["shopping"][0]["quantity"] == "1 cup"
    assert data["shopping"][0]["title"] == "Milk"
    twice = add_recipe_missing_to_shopping(
        data, recipe_id=recipe_id, servings=4, overrides={"1": True}
    )
    assert twice["shopping"] == data["shopping"]

    other = add_recipe(
        twice, title="Generic dessert", servings=4,
        ingredients=[{"name": "Milk", "amount": 2, "unit": "cup"}],
    )
    third_id = other["recipes"][-1]["id"]
    combined = add_recipe_missing_to_shopping(
        other, recipe_id=third_id, servings=4, overrides={"0": False}
    )
    assert len(combined["shopping"]) == 1
    assert combined["shopping"][0]["quantity"] == "3 cup"
    assert len(combined["shopping"][0]["recipe_lines"]) == 2


def test_bought_plus_pantry_stocks_once_while_regular_check_does_not():
    data, recipe_id = recipe_data([
        {"name": "Milk", "amount": 2, "unit": "cup"}
    ])
    data = add_recipe_missing_to_shopping(data, recipe_id=recipe_id, servings=4)
    item_id = data["shopping"][0]["id"]
    stocked = set_shopping_purchased(data, item_id=item_id, stock_pantry=True)
    assert stocked["shopping"][0]["checked"] is True
    assert stocked["pantry"][0]["quantity"] == 2
    again = set_shopping_purchased(stocked, item_id=item_id, stock_pantry=True)
    assert again == stocked
    standard = set_shopping_purchased(data, item_id=item_id, stock_pantry=False)
    assert standard["pantry"] == []
    assert data["shopping"][0]["checked"] is False
    assert recipe_checklist(stocked, recipe_id=recipe_id, servings=4)[0]["have"]


def test_unmeasured_provider_ingredient_is_not_assumed_present():
    data, recipe_id = recipe_data([
        {"name": "Salt", "amount": 1, "unit": "item",
         "note": "to taste", "uncertain": True},
    ])
    data = set_pantry_item(data, name="Salt", quantity=10, unit="item")
    checklist = recipe_checklist(data, recipe_id=recipe_id, servings=4)
    assert checklist[0]["uncertain"] is True
    assert checklist[0]["in_pantry"] == 0
    assert checklist[0]["missing"] == 1
    bought = add_recipe_missing_to_shopping(data, recipe_id=recipe_id, servings=4)
    assert bought["shopping"][0]["quantity"] == "to taste"
    assert "numeric_quantity" not in bought["shopping"][0]


def test_planned_recipe_meal_preserves_original_recipe_and_servings():
    data, recipe_id = recipe_data()
    planned = plan_recipe_meal(
        data, recipe_id=recipe_id, day="2026-12-06",
        meal_type="dinner", servings=6
    )
    assert planned["meals"][0]["recipe_id"] == recipe_id
    assert planned["meals"][0]["servings"] == 6
    assert planned["meals"][0]["day"] == "2026-12-06"
    assert data["meals"] == []
    deleted = remove_recipe(planned, recipe_id=recipe_id)
    assert deleted["recipes"] == []
    assert deleted["meals"][0]["title"] == "Generic dinner"
    assert deleted["meals"][0]["day"] == "2026-12-06"
    assert "recipe_id" not in deleted["meals"][0]
    assert planned["meals"][0]["recipe_id"] == recipe_id


def test_edit_recipe_keeps_identifier_and_validates_ingredient_amounts():
    data, recipe_id = recipe_data()
    updated = edit_recipe(
        data, recipe_id=recipe_id, title="Updated recipe",
        servings=2,ingredients=[{"name":"Milk","amount":1,"unit":"cup"}],
        instructions="Cook gently",
    )
    assert updated["recipes"][0]["id"] == recipe_id
    assert updated["recipes"][0]["title"] == "Updated recipe"
    assert data["recipes"][0]["title"] == "Generic dinner"
    with pytest.raises(ValueError):
        add_recipe(data, title="Bad", servings=4,
                   ingredients=[{"name":"Sugar","amount":0,"unit":"cup"}])
    with pytest.raises(ValueError):
        add_recipe(data, title="Bad", servings=4,
                   ingredients=[{"name":"Sugar","amount":10,"unit":"nonsense"}])


def test_fractional_and_invalid_quantities_are_rejected():
    for bad in ("nan", "inf", -1, "not a number", True):
        with pytest.raises(ValueError):
            set_pantry_item(empty_household(), name="Milk",quantity=bad)
    with pytest.raises(ValueError):
        set_pantry_item(empty_household(), name="Milk", quantity=1, unit="kg of cups")
    with pytest.raises(ValueError):
        recipe_checklist(recipe_data()[0],recipe_id="missing",servings=4)


def test_weekly_meal_planning_allocates_shared_pantry_once():
    data, first_id = recipe_data([
        {"name": "Milk", "amount": 1, "unit": "cup"},
    ])
    data = add_recipe(data,title="Second meal",servings=4,ingredients=[
        {"name": "Milk", "amount": 2, "unit": "cup"},
    ])
    other_id = data["recipes"][-1]["id"]
    data = set_pantry_item(data,name="Milk",quantity=1,unit="cup")
    data = plan_recipe_meal(
        data,recipe_id=first_id,day="2026-12-04",servings=4,
    )
    data = plan_recipe_meal(
        data,recipe_id=other_id,day="2026-12-05",servings=4,
    )
    from custom_components.family_hub.recipes import add_planned_meals_to_shopping

    planned = add_planned_meals_to_shopping(
        data,start_date="2026-12-04",days=7,
    )
    # Three cups needed, one in pantry. Both meals share the same inventory.
    assert len(planned["shopping"]) == 1
    assert planned["shopping"][0]["quantity"] == "2 cup"
    assert planned["shopping"][0]["title"] == "Milk"
    assert data["pantry"][0]["quantity"] == 1
    assert data["shopping"] == []
    assert add_planned_meals_to_shopping(
        planned,start_date="2026-12-04",days=7,
    )["shopping"] == planned["shopping"]


def test_compatible_ingredient_units_merge_with_correct_conversion():
    data, first_id = recipe_data([
        {"name": "Milk", "amount": 1, "unit": "cup"},
    ])
    data = add_recipe(data,title="Another recipe",servings=4,ingredients=[
        {"name": "Milk", "amount": 3, "unit": "tbsp"},
    ])
    second_id = data["recipes"][-1]["id"]
    shopping = add_recipe_missing_to_shopping(
        data,recipe_id=first_id,servings=4,
    )
    shopping = add_recipe_missing_to_shopping(
        shopping,recipe_id=second_id,servings=4,
    )
    assert len(shopping["shopping"]) == 1
    assert shopping["shopping"][0]["numeric_quantity"] == pytest.approx(1.1875)
    assert shopping["shopping"][0]["unit"] == "cup"


def test_same_recipe_can_be_shopped_again_after_previous_items_purchased():
    data, recipe_id = recipe_data([
        {"name": "Milk", "amount": 2, "unit": "cup"},
    ])
    first = add_recipe_missing_to_shopping(data,recipe_id=recipe_id,servings=4)
    purchased = set_shopping_purchased(
        first,item_id=first["shopping"][0]["id"],stock_pantry=False,
    )
    again = add_recipe_missing_to_shopping(
        purchased,recipe_id=recipe_id,servings=4,
    )
    assert len(again["shopping"]) == 2
    assert again["shopping"][0]["checked"] is True
    assert again["shopping"][1]["checked"] is False


def test_unchecked_then_rechecked_purchase_cannot_stock_the_same_item_twice():
    data, recipe_id = recipe_data([
        {"name": "Milk", "amount": 1, "unit": "cup"}
    ])
    data = add_recipe_missing_to_shopping(data,recipe_id=recipe_id,servings=4)
    item_id=data["shopping"][0]["id"]
    purchased=set_shopping_purchased(data,item_id=item_id,stock_pantry=True)
    from custom_components.family_hub.organizer import set_shopping_checked
    unchecked=set_shopping_checked(purchased,item_id=item_id,checked=False)
    again=set_shopping_purchased(unchecked,item_id=item_id,stock_pantry=True)
    assert again["pantry"][0]["quantity"]==1
    assert again["shopping"][0]["pantry_stocked"] is True


def test_edit_pantry_item_keeps_id_and_rejects_conflicting_identity():
    from custom_components.family_hub.recipes import edit_pantry_item
    data=set_pantry_item(empty_household(),name="Milk",quantity=1,unit="cup")
    original_id=data["pantry"][0]["id"]
    changed=edit_pantry_item(data,item_id=original_id,
        name="Oat milk",quantity=2,unit="l")
    assert len(changed["pantry"]) == 1
    assert changed["pantry"][0]["id"] == original_id
    assert changed["pantry"][0]["name"] == "Oat milk"
    assert data["pantry"][0]["name"] == "Milk"
    changed=set_pantry_item(changed,name="Almond milk",quantity=1,unit="l")
    with pytest.raises(ValueError,match="already exists"):
        edit_pantry_item(changed,item_id=original_id,
            name="Almond milk",quantity=4,unit="l")


def test_measurement_preference_converts_display_without_rewriting_recipe():
    from custom_components.family_hub.settings import update_settings
    from custom_components.family_hub.recipes import preferred_measurement
    data, recipe_id = recipe_data([
        {"name":"Flour","amount":453.59237,"unit":"g"},
        {"name":"Milk","amount":2,"unit":"cup"},
    ])
    before = deepcopy(data)
    data = update_settings(data, mass_unit="lb", volume_unit="ml")
    rows=recipe_checklist(data,recipe_id=recipe_id,servings=4)
    assert rows[0]["display_required"] == pytest.approx(1)
    assert rows[0]["display_unit"] == "lb"
    assert rows[1]["display_required"] == pytest.approx(473.176473)
    assert rows[1]["display_unit"] == "ml"
    assert rows[0]["required"] == 453.59237
    assert data["recipes"] == before["recipes"]
    assert preferred_measurement(1,"cup",{"mass_unit":"g","volume_unit":"tbsp"})[0] == pytest.approx(16)
    assert preferred_measurement(200,"g",{"mass_unit":"oz"})[0] == pytest.approx(7.05479239)
    assert preferred_measurement(2,"item",{"mass_unit":"oz"}) == (2, "item")


def test_measurement_preferences_are_validated_and_preserve_existing_data():
    from custom_components.family_hub.settings import update_settings
    data,recipe_id=recipe_data()
    updated=update_settings(data,mass_unit="g",volume_unit="cup")
    assert updated["settings"]["mass_unit"] == "g"
    assert updated["settings"]["volume_unit"] == "cup"
    assert data["settings"]["mass_unit"] == "oz"
    assert updated["recipes"][0]["id"] == recipe_id
    with pytest.raises(ValueError,match="mass_unit"):
        update_settings(data,mass_unit="stone")
    with pytest.raises(ValueError,match="volume_unit"):
        update_settings(data,volume_unit="lb")


def test_delete_saved_recipe_does_not_delete_existing_meal_or_shopping():
    data, recipe_id = recipe_data([
        {"name":"Milk","amount":1,"unit":"cup"},
    ])
    data=plan_recipe_meal(data,recipe_id=recipe_id,day="2026-12-04",servings=4)
    data=add_recipe_missing_to_shopping(data,recipe_id=recipe_id,servings=4)
    old_meal=deepcopy(data["meals"][0])
    old_shopping=deepcopy(data["shopping"])
    result=remove_recipe(data,recipe_id=recipe_id)
    assert result["meals"][0]["id"] == old_meal["id"]
    assert result["meals"][0]["title"] == old_meal["title"]
    assert result["shopping"] == old_shopping
    assert "recipe_id" not in result["meals"][0]
    assert data["recipes"][0]["id"] == recipe_id

"""Native recipe book, measured pantry inventory and missing-ingredient planning.

The pantry is the remembered source of truth. A recipe checklist may override
"have it" for one shopping trip without quietly changing stored inventory.
Quantities are compared only when units have compatible physical dimensions;
unknown measures are left for the person shopping to decide.
"""

from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import re

from .models import new_id, timestamp


# Unit conversion deliberately never crosses mass and volume dimensions.
# A cup of flour cannot safely be converted to grams without density data.
_UNIT = {
    "": ("count", Decimal("1"), "item"),
    "item": ("count", Decimal("1"), "item"),
    "items": ("count", Decimal("1"), "item"),
    "each": ("count", Decimal("1"), "item"),
    "whole": ("count", Decimal("1"), "item"),
    "piece": ("count", Decimal("1"), "item"),
    "pieces": ("count", Decimal("1"), "item"),
    "g": ("mass", Decimal("1"), "g"),
    "gram": ("mass", Decimal("1"), "g"),
    "grams": ("mass", Decimal("1"), "g"),
    "kg": ("mass", Decimal("1000"), "kg"),
    "kilogram": ("mass", Decimal("1000"), "kg"),
    "oz": ("mass", Decimal("28.349523125"), "oz"),
    "ounce": ("mass", Decimal("28.349523125"), "oz"),
    "ounces": ("mass", Decimal("28.349523125"), "oz"),
    "lb": ("mass", Decimal("453.59237"), "lb"),
    "lbs": ("mass", Decimal("453.59237"), "lb"),
    "pound": ("mass", Decimal("453.59237"), "lb"),
    "pounds": ("mass", Decimal("453.59237"), "lb"),
    "ml": ("volume", Decimal("1"), "ml"),
    "milliliter": ("volume", Decimal("1"), "ml"),
    "milliliters": ("volume", Decimal("1"), "ml"),
    "l": ("volume", Decimal("1000"), "l"),
    "liter": ("volume", Decimal("1000"), "l"),
    "liters": ("volume", Decimal("1000"), "l"),
    "tsp": ("volume", Decimal("4.92892159375"), "tsp"),
    "teaspoon": ("volume", Decimal("4.92892159375"), "tsp"),
    "teaspoons": ("volume", Decimal("4.92892159375"), "tsp"),
    "tbsp": ("volume", Decimal("14.78676478125"), "tbsp"),
    "tablespoon": ("volume", Decimal("14.78676478125"), "tbsp"),
    "tablespoons": ("volume", Decimal("14.78676478125"), "tbsp"),
    "cup": ("volume", Decimal("236.5882365"), "cup"),
    "cups": ("volume", Decimal("236.5882365"), "cup"),
    "pint": ("volume", Decimal("473.176473"), "pint"),
    "pints": ("volume", Decimal("473.176473"), "pint"),
    "qt": ("volume", Decimal("946.352946"), "qt"),
    "quart": ("volume", Decimal("946.352946"), "qt"),
    "quarts": ("volume", Decimal("946.352946"), "qt"),
}


def _name(value):
    if not isinstance(value, str):
        raise ValueError("An ingredient name is required")
    result = " ".join(value.strip().split())
    if not result or len(result) > 140:
        raise ValueError("Ingredient name must contain 1 to 140 characters")
    return result


def _number(value, *, zero=False):
    """Use decimal internally to avoid off-by-one shopping quantities."""
    if isinstance(value, bool):
        raise ValueError("Quantity must be numeric")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Quantity must be numeric") from exc
    if not amount.is_finite() or amount > 100000 or (amount < 0 if zero else amount <= 0):
        raise ValueError("Quantity is outside the allowed range")
    return amount


def _unit(value):
    if not isinstance(value, str):
        raise ValueError("Unit must be text")
    cleaned = value.strip().lower()
    if cleaned not in _UNIT:
        raise ValueError(f"Unsupported measurement unit: {value}")
    return _UNIT[cleaned][2]


def _factor(unit):
    dimension, factor, _ = _UNIT[unit]
    return dimension, factor


def _format_amount(amount):
    result = format(amount.quantize(Decimal(".001")).normalize(), "f")
    return result if result != "-0" else "0"


def _ingredient(value):
    if not isinstance(value, dict):
        raise ValueError("Each ingredient must be an object")
    name = _name(value.get("name"))
    amount = _number(value.get("amount"))
    unit = _unit(value.get("unit", "item"))
    record = {"name": name, "amount": float(amount), "unit": unit}
    if value.get("uncertain"):
        note = value.get("note", "")
        if not isinstance(note, str) or len(note) > 100:
            raise ValueError("Unknown ingredient measure must be text")
        record.update({"uncertain": True, "note": note})
    return record


def _pantry_stock(data):
    """Build available amounts in canonical dimensions by normalized name."""
    amounts = {}
    for item in data.get("pantry", []):
        dimension, factor = _factor(item["unit"])
        key = (item["name"].casefold(), dimension)
        amounts[key] = amounts.get(key, Decimal("0")) + _number(
            item["quantity"], zero=True
        ) * factor
    return amounts


def set_pantry_item(data, *, name, quantity, unit="item"):
    """Upsert a pantry amount; quantity zero means out of stock.

    A name/unit pair is stable, and switching to another compatible unit
    requires removing the old entry to avoid silently converting inventory.
    """
    title, measure, amount = _name(name), _unit(unit), _number(quantity, zero=True)
    result = deepcopy(data)
    current = next(
        (item for item in result["pantry"]
         if item["name"].casefold() == title.casefold() and item["unit"] == measure),
        None
    )
    if current is None:
        result["pantry"].append({
            "id": new_id(), "name": title, "unit": measure,
            "quantity": float(amount), "updated_at": timestamp(),
        })
    else:
        current["quantity"] = float(amount)
        current["updated_at"] = timestamp()
    return result


def edit_pantry_item(data, *, item_id, name, quantity, unit="item"):
    """Edit a pantry record by stable ID, including changes to name or unit.

    Editing must never accidentally create a second pantry item. Rejecting a
    collision makes a manual merge decision explicit rather than losing stock.
    """
    title, measure, amount = _name(name), _unit(unit), _number(quantity, zero=True)
    result = deepcopy(data)
    target = next(
        (item for item in result["pantry"] if item["id"] == item_id), None
    )
    if target is None:
        raise ValueError("Pantry item does not exist")
    if any(
        item["id"] != item_id and item["name"].casefold() == title.casefold()
        and item["unit"] == measure
        for item in result["pantry"]
    ):
        raise ValueError("A pantry entry already exists with this name and unit")
    target.update({
        "name": title, "unit": measure, "quantity": float(amount),
        "updated_at": timestamp(),
    })
    return result


def remove_pantry_item(data, *, item_id):
    result = deepcopy(data)
    if not any(item["id"] == item_id for item in result["pantry"]):
        raise ValueError("Pantry item does not exist")
    result["pantry"] = [item for item in result["pantry"] if item["id"] != item_id]
    return result


def add_recipe(
    data, *, title, servings, ingredients, instructions="",
    source_url="", source_provider="family",
):
    """Save a user-owned recipe, with normalized measurable ingredients."""
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 180:
        raise ValueError("A recipe title is required")
    if type(servings) is not int or not 1 <= servings <= 100:
        raise ValueError("Servings must be a whole number from 1 to 100")
    if not isinstance(ingredients, list) or not 1 <= len(ingredients) <= 75:
        raise ValueError("Recipes must have between 1 and 75 ingredients")
    if not isinstance(instructions, str) or len(instructions) > 20000:
        raise ValueError("Instructions must be text")
    if not isinstance(source_url, str) or len(source_url) > 2048:
        raise ValueError("Invalid source URL")
    if source_url and not source_url.startswith(("https://", "http://")):
        raise ValueError("Source URL must use HTTP or HTTPS")
    if source_provider not in ("family", "themealdb"):
        raise ValueError("Unknown recipe provider")
    result = deepcopy(data)
    result["recipes"].append({
        "id": new_id(), "title": title.strip(), "servings": servings,
        "ingredients": [_ingredient(item) for item in ingredients],
        "instructions": instructions.strip(), "source_url": source_url,
        "source_provider": source_provider,
        "created_at": timestamp(),
    })
    return result


def edit_recipe(data, *, recipe_id, title, servings, ingredients, instructions=""):
    """Replace editable content while preserving the recipe's stable ID."""
    original = next((r for r in data["recipes"] if r["id"] == recipe_id), None)
    if original is None:
        raise ValueError("Recipe does not exist")
    # Validate through the same path used for recipe creation.
    candidate = add_recipe(
        data, title=title, servings=servings, ingredients=ingredients,
        instructions=instructions,
    )["recipes"][-1]
    result = deepcopy(data)
    target = next(r for r in result["recipes"] if r["id"] == recipe_id)
    for key in ("title", "servings", "ingredients", "instructions"):
        target[key] = candidate[key]
    return result


def remove_recipe(data, *, recipe_id):
    if any(meal.get("recipe_id") == recipe_id for meal in data.get("meals", [])):
        raise ValueError("Remove planned meals before deleting this recipe")
    result = deepcopy(data)
    if not any(recipe["id"] == recipe_id for recipe in result["recipes"]):
        raise ValueError("Recipe does not exist")
    result["recipes"] = [r for r in result["recipes"] if r["id"] != recipe_id]
    return result


def _recipe(data, recipe_id):
    recipe = next((r for r in data.get("recipes", []) if r["id"] == recipe_id), None)
    if recipe is None:
        raise ValueError("Recipe does not exist")
    return recipe


def recipe_checklist(data, *, recipe_id, servings, overrides=None):
    """Return pantry-aware ingredient quantities and one-trip checkbox state.

    overrides maps ingredient indices to true (have) or false (buy).
    Available pantry amounts are allocated once across duplicate ingredients.
    Quantities with unknown units are never assumed to be interchangeable.
    """
    recipe = _recipe(data, recipe_id)
    if type(servings) is not int or not 1 <= servings <= 100:
        raise ValueError("Servings must be a whole number from 1 to 100")
    if overrides is None:
        overrides = {}
    if not isinstance(overrides, dict):
        raise ValueError("Ingredient overrides must be an object")
    if any(
        not isinstance(key, str) or not key.isdigit()
        or int(key) >= len(recipe["ingredients"]) or type(value) is not bool
        for key, value in overrides.items()
    ):
        raise ValueError("Invalid ingredient checkbox override")

    stock = _pantry_stock(data)
    result = []
    ratio = Decimal(servings) / Decimal(recipe["servings"])
    for index, ingredient in enumerate(recipe["ingredients"]):
        needed = _number(ingredient["amount"]) * ratio
        dim, factor = _factor(ingredient["unit"])
        key = (ingredient["name"].casefold(), dim)
        required = needed * factor
        # Unparsed external measurements such as "a handful" are never
        # treated as equivalent to a measured item in the pantry.
        override = overrides.get(str(index))
        # A manual "have" or "buy" decision belongs only to this shopping
        # trip. Neither state should reserve measured pantry supplies that
        # might be needed for another line of the recipe.
        available = Decimal("0") if ingredient.get("uncertain") or override is not None else min(
            required, stock.get(key, Decimal("0"))
        )
        stock[key] = max(Decimal("0"), stock.get(key, Decimal("0")) - available)
        auto_missing = (required - available) / factor
        missing = (Decimal("0") if override else needed) if override is not None else auto_missing
        result.append({
            "index": index, "name": ingredient["name"],
            "unit": ingredient["unit"],
            "required": float(needed),
            "in_pantry": float(available / factor),
            "missing": float(missing),
            "have": missing == 0,
            "override": override,
            "note": ingredient.get("note", ""),
            "uncertain": bool(ingredient.get("uncertain")),
        })
    return result


def _merge_shopping(result, *, recipe_id, line_index, name, amount, unit, note=""):
    """Combine recipe-generated items and avoid duplicate button presses."""
    token = f"{recipe_id}:{line_index}"
    existing = next(
        (item for item in result["shopping"]
         if not item.get("checked")
         and token in item.get("recipe_lines", [])),
        None
    )
    if existing is not None:
        return False
    target = next(
        (item for item in result["shopping"]
         if not item.get("checked")
         and item.get("recipe_lines")
         and item["title"].casefold() == name.casefold()
         and item.get("unit") in _UNIT
         and _factor(item["unit"])[0] == _factor(unit)[0]
         and not note and not item.get("measure_note")
         and "numeric_quantity" in item),
        None,
    )
    if note:
        # A measure such as "to taste" cannot be safely combined as a number.
        # It still participates in duplicate-click protection above.
        result["shopping"].append({
            "id": new_id(), "title": name, "category": "Ingredients",
            "unit": unit, "quantity": note, "measure_note": note,
            "recipe_lines": [token],
            "checked": False, "created_at": timestamp(),
        })
        return True
    if target is None:
        result["shopping"].append({
            "id": new_id(), "title": name, "category": "Ingredients",
            "unit": unit, "numeric_quantity": float(amount),
            "quantity": note or f"{_format_amount(amount)} {unit}",
            "measure_note": note,
            "recipe_lines": [token],
            "checked": False, "created_at": timestamp(),
        })
    else:
        # Convert a compatible new ingredient to the shopping item's
        # original unit. Never convert between mass and volume.
        _, existing_factor = _factor(target["unit"])
        _, incoming_factor = _factor(unit)
        updated = (
            _number(target["numeric_quantity"], zero=True)
            + amount * incoming_factor / existing_factor
        )
        target["numeric_quantity"] = float(updated)
        target["quantity"] = f"{_format_amount(updated)} {unit}"
        target["recipe_lines"].append(token)
    return True


def add_recipe_missing_to_shopping(data, *, recipe_id, servings, overrides=None):
    """Add missing recipe ingredients without consuming pantry inventory.

    Idempotent per recipe line, so repeated clicks cannot double the list.
    Another recipe can increase an existing ingredient's shopping quantity.
    """
    result = deepcopy(data)
    count = 0
    for item in recipe_checklist(
        result, recipe_id=recipe_id, servings=servings, overrides=overrides
    ):
        if item["missing"] <= 0:
            continue
        count += _merge_shopping(
            result, recipe_id=recipe_id, line_index=item["index"],
            name=item["name"], unit=item["unit"],
            amount=_number(item["missing"]),
            note=item["note"] if item["uncertain"] else "",
        )
    return result


def plan_recipe_meal(data, *, recipe_id, day, meal_type="dinner", servings=4, course="main"):
    """Link a recipe and serving count to the existing meal planner."""
    recipe = _recipe(data, recipe_id)
    if type(servings) is not int or not 1 <= servings <= 100:
        raise ValueError("Servings must be from 1 to 100")
    from .organizer import add_meal
    result = add_meal(
        data, day=day, title=recipe["title"], meal_type=meal_type,
        notes="", course=course,
    )
    result["meals"][-1]["recipe_id"] = recipe_id
    result["meals"][-1]["servings"] = servings
    return result


def add_planned_meals_to_shopping(data, *, start_date, days=7):
    """Shop planned meals together, allocating each pantry quantity only once.

    Generating groceries from several meals independently could count the same
    pantry cup twice. This operation walks recipes in day order, reserves
    pantry stock in memory, then merges genuinely missing amounts into one
    shopping list. Pantry inventory itself is never consumed or changed.
    """
    try:
        start = date.fromisoformat(start_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid shopping plan start date") from exc
    if type(days) is not int or not 1 <= days <= 31:
        raise ValueError("Shopping plan must cover 1 to 31 days")
    end = start + timedelta(days=days)
    result = deepcopy(data)
    stock = _pantry_stock(result)
    planned = sorted(
        (
            meal for meal in result.get("meals", [])
            if meal.get("recipe_id") and not meal.get("made_at")
            and start <= date.fromisoformat(meal["day"]) < end
        ),
        key=lambda meal: (meal["day"], meal["id"]),
    )
    for meal in planned:
        recipe = _recipe(result, meal["recipe_id"])
        ratio = Decimal(meal.get("servings", recipe["servings"])) / Decimal(
            recipe["servings"]
        )
        for index, ingredient in enumerate(recipe["ingredients"]):
            unit = ingredient["unit"]
            required = _number(ingredient["amount"]) * ratio
            dimension, factor = _factor(unit)
            key = (ingredient["name"].casefold(), dimension)
            reserved = Decimal("0") if ingredient.get("uncertain") else min(
                required * factor, stock.get(key, Decimal("0"))
            )
            stock[key] = max(Decimal("0"), stock.get(key, Decimal("0")) - reserved)
            missing = (required * factor - reserved) / factor
            if missing:
                _merge_shopping(
                    result, recipe_id="planned-" + meal["id"],
                    line_index=index, name=ingredient["name"],
                    amount=missing, unit=unit,
                    note=ingredient.get("note", "") if ingredient.get("uncertain") else "",
                )
    return result


def set_shopping_purchased(data, *, item_id, stock_pantry=False):
    """Purchase once; optionally increase matching measured pantry inventory.

    Checking an already purchased item is idempotent. Unchecking does not
    remove pantry stock because items might already have been consumed.
    """
    if type(stock_pantry) is not bool:
        raise ValueError("Stock pantry choice must be true or false")
    result = deepcopy(data)
    item = next((i for i in result["shopping"] if i["id"] == item_id), None)
    if item is None:
        raise ValueError("Shopping item does not exist")
    if item["checked"]:
        return result
    item["checked"] = True
    if stock_pantry and not item.get("pantry_stocked") and item.get("numeric_quantity") is not None:
        title, unit = item["title"], item.get("unit", "item")
        current = next(
            (p for p in result["pantry"]
             if p["name"].casefold() == title.casefold() and p["unit"] == unit),
            None
        )
        amount = _number(item["numeric_quantity"])
        if current is None:
            result = set_pantry_item(
                result, name=title, quantity=float(amount), unit=unit
            )
        else:
            result = set_pantry_item(
                result, name=title,
                quantity=float(_number(current["quantity"], zero=True) + amount),
                unit=unit
            )
        # set_pantry_item returns a fresh snapshot; locate the purchased
        # record again so its stocked marker is actually persisted.
        next(x for x in result["shopping"] if x["id"] == item_id)[
            "pantry_stocked"
        ] = True
    return result

def mark_meal_made(data, *, meal_id, made=True):
    """Consume measured pantry stock once, or undo the recorded deductions.

    Unknown measures and incompatible units require manual inventory review.
    Exhausted entries are removed; partial containers retain their remainder.
    """
    if type(made) is not bool:
        raise ValueError("Made status must be true or false")
    result = deepcopy(data)
    meal = next((m for m in result["meals"] if m["id"] == meal_id), None)
    if meal is None:
        raise ValueError("Meal does not exist")
    if bool(meal.get("made_at")) == made:
        return result

    if not made:
        for used in meal.get("pantry_consumed", []):
            item = next((p for p in result["pantry"]
                         if p["name"].casefold() == used["name"].casefold()
                         and p["unit"] == used["unit"]), None)
            amount = Decimal(str(used["quantity"]))
            if item:
                item["quantity"] = float(Decimal(str(item["quantity"])) + amount)
                item["updated_at"] = timestamp()
            else:
                result["pantry"].append({
                    "id": new_id(), "name": used["name"], "unit": used["unit"],
                    "quantity": float(amount), "updated_at": timestamp(),
                })
        for key in ("made_at", "pantry_consumed", "pantry_untracked"):
            meal.pop(key, None)
        return result

    consumed = []
    untracked = []
    recipe = _recipe(result, meal["recipe_id"]) if meal.get("recipe_id") else None
    if recipe:
        ratio = Decimal(meal.get("servings", recipe["servings"])) / Decimal(recipe["servings"])
        for ingredient in recipe["ingredients"]:
            name = ingredient["name"]
            if ingredient.get("uncertain"):
                untracked.append(name)
                continue
            dimension, factor = _factor(ingredient["unit"])
            remaining = _number(ingredient["amount"]) * ratio * factor
            # Never convert a bottle count to teaspoons or mass to volume.
            for item in list(result["pantry"]):
                item_dimension, item_factor = _factor(item["unit"])
                if (item["name"].casefold() != name.casefold()
                        or item_dimension != dimension or remaining <= 0):
                    continue
                available = _number(item["quantity"], zero=True) * item_factor
                used = min(remaining, available)
                if not used:
                    continue
                amount = used / item_factor
                balance = available - used
                consumed.append({"name": item["name"], "unit": item["unit"],
                                 "quantity": float(amount)})
                if balance <= Decimal("0.000000001"):
                    result["pantry"].remove(item)
                else:
                    item["quantity"] = float(balance / item_factor)
                    item["updated_at"] = timestamp()
                remaining -= used
            if remaining > Decimal("0.000000001"):
                untracked.append(name)
    meal["made_at"] = timestamp()
    meal["pantry_consumed"] = consumed
    meal["pantry_untracked"] = list(dict.fromkeys(untracked))
    return result


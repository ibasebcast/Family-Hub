"""Authenticated WebSocket API for Family Hub.

Home Assistant already authenticates WebSocket sessions. Reads are restricted
to admins or linked members. Mutations require administrator privileges until
fine-grained child/approver permissions are implemented and tested.
"""

from datetime import date
import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import callback
from .const import DOMAIN
from . import tablet
from .household import add_chore, add_member, add_reward, claim_chore, unclaim_chore, review_chore, redeem_reward
from .organizer import add_event, add_meal, add_shopping_item, set_shopping_checked
from .routines import add_routine, complete_routine_step, set_presence
from .exports import export_household, validate_backup
from .room import set_room_entities
from .announcements import add_announcement, remove_announcement
from .settings import update_settings
from .editing import edit_record, delete_record
from .calendar_adapter import collect_calendar_events
from .permissions import can_act_as_member, linked_member
from .reward_requests import review_redemption
from .custody import add_rotation, rotation_schedule
from .chore_schedule import (change_chore_schedule, due_assignments,
                             schedule_preview, schedule_summary)
from .dashboard_templates import templates_for_members
from .dashboard_manager import async_ensure_dashboards_safely
from .storage import empty_household
from .reminders import add_reminder, complete_reminder
from .recipes import (
    add_recipe, edit_recipe, remove_recipe, set_pantry_item, edit_pantry_item,
    remove_pantry_item, recipe_checklist, add_recipe_missing_to_shopping,
    plan_recipe_meal, set_shopping_purchased, add_planned_meals_to_shopping,
    mark_meal_made,
)
from .recipe_sources import search_recipes, lookup_recipe, browse_recipes_by_protein

from .adjustments import credit_chore, strike_chore, trade_chores

ADJUSTMENTS = {"credit_chore", "strike_chore", "trade_chores"}

COMMANDS = {
    "credit_chore": (credit_chore, {
        vol.Required("chore_id"): str, vol.Required("member_id"): str,
        vol.Required("work_date"): str, vol.Required("expected_points"): int}),
    "strike_chore": (strike_chore, {vol.Required("completion_id"): str}),
    "trade_chores": (trade_chores, {vol.Required(key): str for key in
        ("first", "second", "first_owner", "second_owner", "work_date")}),
    "change_chore_schedule": (change_chore_schedule, {
        vol.Required("action"): vol.In(["configure", "pause", "resume", "skip", "forward", "backward"]),
        vol.Optional("anchor"): str,
        vol.Optional("weeks"): vol.All(int, vol.Range(min=1, max=52)),
        vol.Optional("weekdays"): [int],
        vol.Optional("until"): str,
        vol.Optional("week_of"): str,
    }),
    # Inventory and recipes are administrator-managed. Linked members cannot
    # enumerate pantry contents or modify a shared grocery budget.
    "set_pantry_item": (set_pantry_item, {
        vol.Required("name"): str,
        vol.Required("quantity"): vol.Coerce(float),
        vol.Optional("unit", default="item"): str,
    }),
    "edit_pantry_item": (edit_pantry_item, {
        vol.Required("item_id"): str,
        vol.Required("name"): str,
        vol.Required("quantity"): vol.Coerce(float),
        vol.Optional("unit", default="item"): str,
    }),
    "remove_pantry_item": (remove_pantry_item, {
        vol.Required("item_id"): str,
    }),
    "add_recipe": (add_recipe, {
        vol.Required("title"): str,
        vol.Required("servings"): vol.All(int, vol.Range(min=1, max=100)),
        vol.Required("ingredients"): [dict],
        vol.Optional("instructions", default=""): str,
        vol.Optional("source_url", default=""): str,
    }),
    "edit_recipe": (edit_recipe, {
        vol.Required("recipe_id"): str,
        vol.Required("title"): str,
        vol.Required("servings"): vol.All(int, vol.Range(min=1, max=100)),
        vol.Required("ingredients"): [dict],
        vol.Optional("instructions", default=""): str,
    }),
    "remove_recipe": (remove_recipe, {
        vol.Required("recipe_id"): str,
    }),
    "add_recipe_missing_to_shopping": (add_recipe_missing_to_shopping, {
        vol.Required("recipe_id"): str,
        vol.Required("servings"): vol.All(int, vol.Range(min=1, max=100)),
        vol.Optional("overrides", default={}): dict,
    }),
    "add_planned_meals_to_shopping": (add_planned_meals_to_shopping, {
        vol.Required("start_date"): str,
        vol.Optional("days", default=7): vol.All(int, vol.Range(min=1, max=31)),
    }),
    "plan_recipe_meal": (plan_recipe_meal, {
        vol.Required("recipe_id"): str,
        vol.Required("day"): str,
        vol.Optional("meal_type", default="dinner"): vol.In(
            ["breakfast", "lunch", "dinner", "snack"]
        ),
        vol.Required("servings"): vol.All(int, vol.Range(min=1, max=100)),
        vol.Optional("course", default="main"): vol.In(["main", "appetizer", "side", "dessert", "beverage", "other"]),
    }),
    "mark_meal_made": (mark_meal_made, {
        vol.Required("meal_id"): str,
        vol.Optional("made", default=True): bool,
    }),
    "set_shopping_purchased": (set_shopping_purchased, {
        vol.Required("item_id"): str,
        vol.Optional("stock_pantry", default=False): bool,
    }),
    "add_rotation": (add_rotation, {vol.Required("member_ids"): [str], vol.Required("starts_on"): str, vol.Required("households"): [str], vol.Optional("days_per_block", default=7): vol.All(int, vol.Range(min=1, max=365))}),
    "add_reminder": (add_reminder, {
        vol.Required("title"): str,
        vol.Required("due_at"): str,
        vol.Optional("member_ids", default=[]): [str],
        vol.Optional("message", default=""): str,
    }),
    "complete_reminder": (complete_reminder, {
        vol.Required("reminder_id"): str,
        vol.Optional("member_id"): str,
        vol.Optional("completed", default=True): bool,
    }),
    "review_redemption": (review_redemption, {vol.Required("redemption_id"): str, vol.Required("status"): vol.In(["approved", "fulfilled", "declined"])}),
    "edit_record": (edit_record, {vol.Required("collection"): str, vol.Required("record_id"): str, vol.Required("changes"): dict}),
    "delete_record": (delete_record, {vol.Required("collection"): str, vol.Required("record_id"): str}),
    "add_announcement": (add_announcement, {
        vol.Required("title"): str, vol.Required("message"): str,
        vol.Optional("expires_at"): str,
    }),
    "remove_announcement": (remove_announcement, {
        vol.Required("announcement_id"): str,
    }),
    "update_settings": (update_settings, {
        vol.Optional("currency_name"): str,
        vol.Optional("recipe_weight_unit"): vol.In(["original", "g", "kg", "oz", "lb"]),
        vol.Optional("recipe_volume_unit"): vol.In(["original", "ml", "l", "cup", "tbsp", "tsp"]),
        vol.Optional("calendar_entities"): [str],
        vol.Optional("display_user_ids"): [str],
    }),
    "set_room_entities": (set_room_entities, {
        vol.Required("member_id"): str,
        vol.Required("entity_ids"): [str],
    }),
    "add_routine": (add_routine, {
        vol.Required("title"): str, vol.Required("member_ids"): [str],
        vol.Required("steps"): [str],
    }),
    "complete_routine_step": (complete_routine_step, {
        vol.Required("routine_id"): str, vol.Required("step_id"): str,
        vol.Required("member_id"): str, vol.Required("day"): str,
    }),
    "set_presence": (set_presence, {
        vol.Required("member_id"): str, vol.Required("present"): bool,
    }),
    "add_shopping_item": (add_shopping_item, {
        vol.Required("title"): str,
        vol.Optional("quantity", default="1"): str,
        vol.Optional("category", default="General"): str,
    }),
    "set_shopping_checked": (set_shopping_checked, {
        vol.Required("item_id"): str, vol.Required("checked"): bool,
    }),
    "add_meal": (add_meal, {
        vol.Optional("course", default="main"): vol.In(["main", "appetizer", "side", "dessert", "beverage", "other"]),
        vol.Required("day"): str, vol.Required("title"): str,
        vol.Optional("meal_type", default="dinner"): vol.In(["breakfast", "lunch", "dinner", "snack"]),
        vol.Optional("notes", default=""): str,
    }),
    "add_event": (add_event, {
        vol.Required("title"): str, vol.Required("starts_at"): str,
        vol.Required("ends_at"): str,
        vol.Optional("member_ids", default=[]): [str],
        vol.Optional("notes", default=""): str,
    }),
    "add_member": (add_member, {
        vol.Required("name"): str,
        vol.Optional("role", default="child"): vol.In(["child", "adult"]),
        vol.Optional("ha_user_id"): str,
        vol.Optional("color", default="#64748b"): str,
    }),
    "add_chore": (add_chore, {
        vol.Required("title"): str,
        vol.Required("assignee_ids"): [str],
        vol.Optional("points", default=0): vol.All(int, vol.Range(min=0, max=100000)),
        vol.Optional("recurrence", default="daily"): vol.In(["once", "daily", "weekly"]),
        vol.Optional("approval_required", default=False): bool,
        vol.Optional("description", default=""): str,
        vol.Optional("rotation_days"): vol.All(int, vol.Range(min=1, max=365)),
        vol.Optional("rotation_start"): str,
        vol.Optional("schedule"): dict,
    }),
    "add_reward": (add_reward, {
        vol.Required("title"): str,
        vol.Required("cost"): vol.All(int, vol.Range(min=0)),
        vol.Optional("description", default=""): str,
    }),
    "claim_chore": (claim_chore, {
        vol.Required("chore_id"): str, vol.Required("member_id"): str,
    }),
    "unclaim_chore": (unclaim_chore, {
        vol.Required("completion_id"): str, vol.Required("member_id"): str,
    }),
    "review_chore": (review_chore, {
        vol.Required("completion_id"): str, vol.Required("approver_id"): str,
        vol.Required("approved"): bool,
    }),
    "redeem_reward": (redeem_reward, {
        vol.Required("member_id"): str, vol.Required("reward_id"): str,
    }),
}


def _store(hass):
    """Return the configured household's persistent storage."""
    entries = hass.data.get(DOMAIN, {})
    if len(entries) != 1:
        raise ValueError("Exactly one configured household is required")
    return next(iter(entries.values()))


def _display_state(data):
    """Return only shared, read-only information for a kiosk account.

    Member details, audit trails, device controls and pending approvals are
    deliberately withheld. The administrator must explicitly allowlist each
    Home Assistant user who should see the shared family display.
    """
    state = empty_household()
    # The display account is explicitly allowlisted by an administrator.
    # Expose only shared presentation fields, never account links, audit
    # details, private notes or pending approval information.
    state["members"] = [
        {"id": member["id"], "name": member["name"],
         "role": member.get("role", "child"),
         "color": member.get("color", "#64748b")}
        for member in data["members"]
    ]
    state["chores"] = [
        {"id": chore["id"], "title": chore.get("title", "Chore"),
         "assignee_ids": chore["assignee_ids"],
         "points": chore.get("points", 0),
         "recurrence": chore.get("recurrence", "daily"),
         "rotation_days": chore.get("rotation_days"),
         "rotation_start": chore.get("rotation_start")}
        for chore in data["chores"]
    ]
    # Only the completed marker is shared. Pending and rejected approvals,
    # reviewer identities and timestamped audit history remain private.
    state["completions"] = [
        {"chore_id": item["chore_id"], "member_id": item["member_id"],
         "period": item["period"], "status": "approved"}
        for item in data["completions"] if item.get("status") == "approved"
    ]
    state["transactions"] = [
        {"member_id": item["member_id"], "amount": item["amount"]}
        for item in data["transactions"]
    ]
    state["routines"] = [
        {"id": routine["id"], "title": routine["title"],
         "member_ids": routine["member_ids"],
         "steps": [
             {"id": step["id"], "title": step["title"]}
             for step in routine["steps"]
         ]}
        for routine in data["routines"]
    ]
    state["routine_completions"] = [
        {"routine_id": item["routine_id"], "step_id": item["step_id"],
         "member_id": item["member_id"], "day": item["day"]}
        for item in data["routine_completions"]
    ]
    state["rewards"] = [
        {"id": reward["id"], "title": reward["title"],
         "cost": reward["cost"]}
        for reward in data["rewards"]
    ]
    state["events"] = [
        {"title": event["title"], "starts_at": event["starts_at"],
         "ends_at": event["ends_at"],
         "member_ids": event.get("member_ids", [])}
        for event in data["events"]
    ]
    state["shopping"] = [
        {"title": item["title"], "checked": item["checked"],
         "quantity": item.get("quantity", "1")}
        for item in data["shopping"]
    ]
    state["meals"] = [
        {"title": item["title"], "day": item["day"],
         "meal_type": item["meal_type"], "course": item.get("course", "main"), "made_at": item.get("made_at")}
        for item in data["meals"]
    ]
    state["announcements"] = [
        {"title": item["title"], "message": item["message"],
         "expires_at": item.get("expires_at")}
        for item in data["announcements"]
    ]
    state["settings"] = {
        "currency_name": data.get("settings", {}).get("currency_name", "Points")
    }
    return state


def _is_display_account(data, user):
    """Check an explicit user-ID allowlist, never an arbitrary account role."""
    return user.id in data.get("settings", {}).get("display_user_ids", [])


@websocket_api.websocket_command({vol.Required("type"): "family_hub/state"})
@websocket_api.async_response
async def websocket_state(hass, connection, msg):
    """Return the household state, filtered to a linked child's own records."""
    try:
        data = await _store(hass).snapshot()
        from homeassistant.util import dt as dt_util
        today = dt_util.now().date()
        due = due_assignments(data, today)
        summary = schedule_summary(data, today)
        if connection.user.is_admin:
            data["shared_tablet"] = True
            data["due_chores"] = due
            data["chore_schedule_summary"] = summary
            data["chore_schedule_preview"] = schedule_preview(data, today)
            connection.send_result(msg["id"], data)
            return
        if tablet.authorized(hass, connection.user):
            state = _display_state(data)
            state.update(shared_tablet=True, due_chores=due, chore_schedule_summary=summary,
                         shopping=data["shopping"], pantry=data.get("pantry", []),
                         presence=data.get("presence", {}))
            state["completions"] = [{k: c[k] for k in ("chore_id", "member_id", "period", "status")}
                                    for c in data["completions"] if c["status"] in ("approved", "pending")]
            connection.send_result(msg["id"], state)
            return
        if _is_display_account(data, connection.user):
            state = _display_state(data)
            state["due_chores"] = due
            state["chore_schedule_summary"] = {"status": summary["status"], "today": summary["today"]}
            state["presence"] = data.get("presence", {})
            connection.send_result(msg["id"], state)
            return
        member = next((m for m in data["members"]
                       if m.get("ha_user_id") == connection.user.id), None)
        if member is None:
            connection.send_error(msg["id"], "unauthorized", "No linked household member")
            return
        # Do not expose other members' points or private records.
        allowed = member["id"]
        data["due_chores"] = {key: [allowed] for key, ids in due.items() if allowed in ids}
        data["chore_schedule_summary"] = {"status": summary["status"], "today": summary["today"]}
        data.pop("chore_schedule", None)
        data.pop("chore_trades", None)
        data.pop("chore_audit", None)
        data["members"] = [member]
        data["chores"] = [c for c in data["chores"] if allowed in c["assignee_ids"]]
        data["completions"] = [c for c in data["completions"] if c["member_id"] == allowed]
        data["transactions"] = [t for t in data["transactions"] if t["member_id"] == allowed]
        data["reminders"] = [
            reminder for reminder in data.get("reminders", [])
            if not reminder.get("member_ids")
            or allowed in reminder["member_ids"]
        ]
        data["redemptions"] = [r for r in data.get("redemptions", []) if r["member_id"] == allowed]
        data["room_entities"] = {allowed: data.get("room_entities", {}).get(allowed, [])}
        data["presence"] = {allowed: data.get("presence", {}).get(allowed, True)}
        data["calendar_entities"] = []
        # Private administrator settings include display-account IDs and
        # must not be disclosed to ordinary linked members.
        data["settings"] = {
            "currency_name": data.get("settings", {}).get("currency_name", "Points")
        }
        data["rotations"] = [r for r in data.get("rotations", [])
                             if allowed in r.get("member_ids", [])]
        data["routines"] = [r for r in data["routines"] if allowed in r["member_ids"]]
        data["routine_completions"] = [c for c in data["routine_completions"] if c["member_id"] == allowed]
        # Shared organizer data remains administrator-only until visibility controls exist.
        for section in ("events", "meals", "shopping", "announcements",
                        "pantry", "recipes"):
            data[section] = []
        connection.send_result(msg["id"], data)
    except ValueError as exc:
        connection.send_error(msg["id"], "invalid_state", str(exc))


@websocket_api.websocket_command({vol.Required("type"): "family_hub/export"})
@websocket_api.async_response
async def websocket_export(hass, connection, msg):
    """Let administrators download a complete snapshot without modifying it."""
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    try:
        data = await _store(hass).snapshot()
        connection.send_result(msg["id"], export_household(data))
    except ValueError as exc:
        connection.send_error(msg["id"], "invalid_state", str(exc))


@websocket_api.websocket_command({vol.Required("type"): "family_hub/calendar", vol.Optional("days", default=30): vol.All(int, vol.Range(min=1, max=366))})
@websocket_api.async_response
async def websocket_calendar(hass, connection, msg):
    """Return upcoming events from selected Home Assistant calendars."""
    try:
        data = await _store(hass).snapshot()
        if not connection.user.is_admin and not tablet.authorized(hass, connection.user) and not _is_display_account(data, connection.user):
            connection.send_error(msg["id"], "unauthorized", "Shared calendar access required")
            return
        events = await collect_calendar_events(hass, data.get("calendar_entities", []), days=msg["days"])
        connection.send_result(msg["id"], events)
    except (ValueError, KeyError) as exc:
        connection.send_error(msg["id"], "calendar_error", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): "family_hub/import",
    vol.Required("backup"): dict,
    vol.Required("confirm_replace"): True,
})
@websocket_api.async_response
async def websocket_import(hass, connection, msg):
    """Restore a validated backup only after explicit administrator confirmation."""
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    try:
        restored = validate_backup(msg["backup"])
        async with hass.data[DOMAIN + "_mutation_lock"]:
            await _store(hass).save(restored)
        # A restored backup may include members whose dashboards do not yet
        # exist. Sync after releasing the mutation lock, without changing
        # any previously customized dashboard configuration.
        await async_ensure_dashboards_safely(hass, restored.get("members", []))
        connection.send_result(msg["id"], {"success": True})
    except (ValueError, KeyError, TypeError) as exc:
        connection.send_error(msg["id"], "invalid_backup", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): "family_hub/rotation_schedule",
    vol.Required("starts_on"): str,
    vol.Optional("days", default=30): vol.All(int, vol.Range(min=1, max=366)),
})
@websocket_api.async_response
async def websocket_rotation_schedule(hass, connection, msg):
    """Read a rotation schedule scoped to the authenticated member."""
    try:
        data = await _store(hass).snapshot()
        member_id = None
        if not connection.user.is_admin:
            member = linked_member(data, connection.user.id)
            if member is None:
                connection.send_error(msg["id"], "unauthorized", "No linked household member")
                return
            member_id = member["id"]
        connection.send_result(msg["id"], rotation_schedule(
            data, starts_on=msg["starts_on"], days=msg["days"], member_id=member_id
        ))
    except ValueError as exc:
        connection.send_error(msg["id"], "invalid_request", str(exc))


@websocket_api.websocket_command({vol.Required("type"): "family_hub/dashboard_templates"})
@websocket_api.async_response
async def websocket_dashboard_templates(hass, connection, msg):
    """Give administrators editable dashboard starter configurations.

    Ordinary member accounts must not receive a catalog of every other member,
    even though each member's state endpoint is separately permission-scoped.
    """
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    try:
        snapshot = await _store(hass).snapshot()
        connection.send_result(
            msg["id"], templates_for_members(snapshot["members"])
        )
    except (ValueError, KeyError) as exc:
        connection.send_error(msg["id"], "invalid_state", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): "family_hub/recipe_checklist",
    vol.Required("recipe_id"): str,
    vol.Required("servings"): vol.All(int, vol.Range(min=1, max=100)),
    vol.Optional("overrides", default={}): dict,
})
@websocket_api.async_response
async def websocket_recipe_checklist(hass, connection, msg):
    """Evaluate one recipe against the saved pantry without changing it."""
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    try:
        data = await _store(hass).snapshot()
        items = recipe_checklist(
            data, recipe_id=msg["recipe_id"], servings=msg["servings"],
            overrides=msg["overrides"],
        )
        connection.send_result(msg["id"], items)
    except (ValueError, KeyError) as exc:
        connection.send_error(msg["id"], "invalid_request", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): "family_hub/recipe_search",
    vol.Required("query"): str,
})
@websocket_api.async_response
async def websocket_recipe_search(hass, connection, msg):
    """Search TheMealDB through HA's async session, never from the browser."""
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    try:
        results = await search_recipes(hass, msg["query"])
        connection.send_result(msg["id"], results)
    except ValueError as exc:
        connection.send_error(msg["id"], "provider_error", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): "family_hub/recipe_protein_search",
    vol.Required("protein"): str,
    vol.Optional("ingredient", default=""): str,
})
@websocket_api.async_response
async def websocket_recipe_protein_search(hass, connection, msg):
    """Browse recipes for a curated main protein using TheMealDB filters."""
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    try:
        results = await browse_recipes_by_protein(hass, msg["protein"], msg.get("ingredient", ""))
        connection.send_result(msg["id"], results)
    except ValueError as exc:
        connection.send_error(msg["id"], "provider_error", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): "family_hub/recipe_import",
    vol.Required("provider_id"): str,
})
@websocket_api.async_response
async def websocket_recipe_import(hass, connection, msg):
    """Import a selected remote recipe into the family's editable recipe book."""
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    try:
        # Remote I/O must not hold the household mutation lock.
        recipe = await lookup_recipe(hass, msg["provider_id"])
        async with hass.data[DOMAIN + "_mutation_lock"]:
            store = _store(hass)
            snapshot = await store.snapshot()
            updated = add_recipe(snapshot, **recipe)
            await store.save(updated)
        connection.send_result(msg["id"], {"success": True})
    except (ValueError, TypeError) as exc:
        connection.send_error(msg["id"], "provider_error", str(exc))


@websocket_api.websocket_command({
    vol.Required("type"): "family_hub/frontend_version",
})
@websocket_api.async_response
async def websocket_frontend_version(hass, connection, msg):
    """Expose only the active frontend revision to authenticated clients."""
    connection.send_result(msg["id"], hass.data.get("family_hub_frontend_version"))


def register_api(hass):
    """Register commands once during integration setup."""
    websocket_api.async_register_command(hass, websocket_state)
    websocket_api.async_register_command(hass, websocket_export)
    websocket_api.async_register_command(hass, websocket_calendar)
    websocket_api.async_register_command(hass, websocket_import)
    websocket_api.async_register_command(hass, websocket_rotation_schedule)
    websocket_api.async_register_command(hass, websocket_dashboard_templates)
    websocket_api.async_register_command(hass, websocket_recipe_checklist)
    websocket_api.async_register_command(hass, websocket_recipe_search)
    websocket_api.async_register_command(hass, websocket_frontend_version)
    websocket_api.async_register_command(hass, websocket_recipe_protein_search)
    websocket_api.async_register_command(hass, websocket_recipe_import)
    for action, (operation, fields) in COMMANDS.items():
        # Freeze loop variables in this factory to avoid late binding bugs.
        def make_handler(name, function, schema_fields):
            @websocket_api.websocket_command({
                vol.Required("type"): f"family_hub/{name}", **schema_fields
            })
            @websocket_api.async_response
            async def handler(hass, connection, msg):
                if not connection.user.is_admin and not tablet.authorized(hass, connection.user) and name not in ("claim_chore", "unclaim_chore", "redeem_reward", "complete_routine_step", "set_presence", "complete_reminder"):
                    connection.send_error(msg["id"], "unauthorized", "Administrator required")
                    return
                try:
                    store = _store(hass)
                    # Serialize read/modify/write at the application layer.
                    async with hass.data[DOMAIN + "_mutation_lock"]:
                        snapshot = await store.snapshot()
                        kwargs = {k: v for k, v in msg.items() if k not in ("id", "type")}
                        if not connection.user.is_admin:
                            if tablet.authorized(hass, connection.user):
                                if not tablet.permitted(snapshot, name, kwargs):
                                    raise ValueError("Parent authorization required")
                            elif (name not in ("claim_chore", "unclaim_chore", "redeem_reward",
                                              "complete_routine_step", "set_presence", "complete_reminder")
                                  or not can_act_as_member(snapshot, connection.user, kwargs.get("member_id"))):
                                raise ValueError("Not authorized for this household member")
                        if name in ADJUSTMENTS:
                            kwargs["actor"] = connection.user.id
                        if name in ADJUSTMENTS or name in ("claim_chore", "change_chore_schedule"):
                            from homeassistant.util import dt as dt_util
                            kwargs["day"] = dt_util.now().date()
                        if name == "complete_routine_step" and not connection.user.is_admin:
                            from homeassistant.util import dt as dt_util
                            if kwargs["day"] != dt_util.now().date().isoformat():
                                raise ValueError("Members can only complete routine steps for today")
                        updated = function(snapshot, **kwargs)
                        await store.save(updated)
                    # A new member gets a personal dashboard immediately.
                    # Dashboard failures do not undo the successful household
                    # mutation; future setups will safely retry missing ones.
                    if name == "add_member":
                        await async_ensure_dashboards_safely(
                            hass, updated["members"]
                        )
                    connection.send_result(msg["id"], {"success": True})
                except (ValueError, TypeError, KeyError) as exc:
                    connection.send_error(msg["id"], "invalid_request", str(exc))
            return handler
        websocket_api.async_register_command(hass, make_handler(action, operation, fields))

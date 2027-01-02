"""Explicit shared device access, separate from household backup and wall users."""
import asyncio
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .dashboard_manager import _live_dashboard_collection, _DASHBOARD_LOCK_KEY

KEY = DOMAIN + "_tablet_users"
PATH = "family-hub-home"
TASKS = {"claim_chore", "redeem_reward", "complete_routine_step"}
ORGANIZER = {"add_shopping_item", "set_shopping_checked", "add_meal", "set_pantry_item"}


def authorized(hass, user):
    return hass is not None and user.id in hass.data.get(KEY, ())


def permitted(data, name, args):
    if name in ORGANIZER:
        return True
    return name in TASKS and any(
        member["id"] == args.get("member_id") and member.get("role") == "child"
        for member in data["members"]
    )


async def load_users(hass):
    hass.data[KEY] = set(await Store(hass, 1, KEY).async_load() or [])


async def configure(hass, user_id, enabled):
    """Only the admin service can provision this generic, data-free shell."""
    user = await hass.auth.async_get_user(user_id)
    if enabled and (not user or not user.is_active or user.system_generated or user.is_admin):
        raise ValueError("Select an active ordinary Home Assistant account")
    async with hass.data.setdefault(_DASHBOARD_LOCK_KEY, asyncio.Lock()):
        users = set(hass.data.get(KEY, ()))
        if enabled:
            collection = _live_dashboard_collection(hass)
            dashboards = hass.data[LOVELACE_DATA].dashboards
            config = {"title": "Family Hub", "views": [
                {"title": "Today", "path": "today", "type": "panel",
                 "cards": [{"type": "custom:family-hub-shared-card"}]}]}
            item = next((i for i in collection.async_items() if i["url_path"] == PATH), None)
            if item is None:
                item = await collection.async_create_item({
                    "url_path": PATH, "title": "Family Hub · Tablet", "icon": "mdi:tablet",
                    "show_in_sidebar": True, "require_admin": False})
                try:
                    await dashboards[PATH].async_save(config)
                except Exception:
                    await collection.async_delete_item(item["id"])
                    raise
            loaded = await dashboards[PATH].async_load(False)
            if (loaded.get("views") != config["views"] or item.get("require_admin")
                    or not item.get("show_in_sidebar")):
                raise ValueError("Shared dashboard path occupied or hidden. Check dashboard settings.")
            users.add(user_id)
        else:
            users.discard(user_id)
        await Store(hass, 1, KEY).async_save(sorted(users))
        hass.data[KEY] = users
        return {"enabled": user_id in users, "dashboard": "/" + PATH + "/today"}

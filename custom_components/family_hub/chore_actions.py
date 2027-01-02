"""Admin actions sharing validation, storage and locking with the dashboard."""
import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from .api import COMMANDS, _store
from .chore_schedule import due_assignments, schedule_preview, schedule_summary
from .const import DOMAIN
from .editing import edit_record, delete_record


def chore_report(data, today):
    """Exclude account IDs, user links, private settings and unrelated history."""
    return {
        "members": [{key: member[key] for key in ("id", "name")}
                    for member in data["members"]],
        "chores": data["chores"],
        "routines": data["routines"],
        "rewards": data["rewards"],
        "due": due_assignments(data, today),
        "schedule": schedule_summary(data, today),
        "preview": schedule_preview(data, today),
    }


def register_chore_actions(hass):
    async def read(call):
        try:
            data = await _store(hass).snapshot()
            return chore_report(data, dt_util.now().date())
        except (ValueError, KeyError, TypeError) as exc:
            raise HomeAssistantError(str(exc)) from exc

    async def write(call):
        try:
            async with hass.data[DOMAIN + "_mutation_lock"]:
                store = _store(hass)
                data = await store.snapshot()
                args = dict(call.data)
                if call.service == "edit_chore":
                    updated = edit_record(data, collection="chores", **args)
                elif call.service == "delete_chore":
                    updated = delete_record(data, collection="chores", record_id=args["record_id"])
                else:
                    if call.service == "change_chore_schedule":
                        args["day"] = dt_util.now().date()
                    updated = COMMANDS[call.service][0](data, **args)
                await store.save(updated)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HomeAssistantError(str(exc)) from exc

    async_register_admin_service(
        hass, DOMAIN, "list_chores", read, schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    schemas = {
        "add_chore": COMMANDS["add_chore"][1],
        "change_chore_schedule": COMMANDS["change_chore_schedule"][1],
        "edit_chore": {vol.Required("record_id"): str, vol.Required("changes"): dict},
        "delete_chore": {vol.Required("record_id"): str,
                         vol.Required("confirm"): vol.All(bool, vol.IsTrue())},
    }
    for name, fields in schemas.items():
        async_register_admin_service(hass, DOMAIN, name, write, schema=vol.Schema(fields))

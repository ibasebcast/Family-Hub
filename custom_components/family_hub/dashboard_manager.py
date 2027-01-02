"""Install missing editable Lovelace dashboards through Home Assistant's live collection.

Home Assistant's dashboard collection owns the metadata, sidebar panels and
storage lifecycle. Creating a second collection or editing .storage directly
would bypass its change listeners and risk losing other dashboards.

Only missing dashboards are created. The recognized pre-release stock home and
wall layouts can be upgraded in place; user-modified views are never replaced.
"""

import asyncio
from copy import deepcopy
import logging

from homeassistant.components import frontend, websocket_api
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.dashboard import DashboardsCollection

from .const import DOMAIN
from .dashboard_templates import templates_for_members, family_dashboard, tablet_dashboard

_LOGGER = logging.getLogger(__name__)

# Share a lock across initial setup and subsequent member additions/imports.
_DASHBOARD_LOCK_KEY = DOMAIN + "_dashboard_lock"


def _live_dashboard_collection(hass):
    """Resolve the collection already registered by the Lovelace component.

    Home Assistant currently exposes this collection through the bound
    `lovelace/dashboards/list` WebSocket handler rather than directly on
    LovelaceData. Verify the type so an incompatible Home Assistant upgrade
    fails safely instead of writing dashboards using a detached collection.
    """
    registered = hass.data.get(websocket_api.DOMAIN, {})
    command = registered.get("lovelace/dashboards/list")
    handler = command[0] if isinstance(command, tuple) and command else None
    owner = getattr(handler, "__self__", None)
    live = getattr(owner, "storage_collection", None)
    if not isinstance(live, DashboardsCollection):
        raise RuntimeError("Home Assistant's live Lovelace dashboard collection is unavailable")
    return live


async def _upgrade_pre_release_layout(path, dashboard):
    """Replace only the recognizable old stock home/wall view.

    Family Hub has not reached a stable release. Early testing installs used
    a stacked overview, weather and announcement cards. They need one small,
    targeted view upgrade to show the new calendar-first command center.
    This does not touch other views, member dashboards or household storage.
    Any edited/custom view that differs from the stock cards is left alone.
    """
    legacy = {
        "family-hub": [
            {"type": "custom:family-hub-overview-card"},
            {"type": "custom:family-hub-announcements-card"},
            {"type": "custom:family-hub-weather-card"},
        ],
        "family-hub-wall": [
            {"type": "custom:family-hub-overview-card"},
            {"type": "custom:family-hub-weather-card"},
        ],
    }
    if path not in legacy or not hasattr(dashboard, "async_load"):
        return False
    try:
        current = await dashboard.async_load(False)
    except Exception:
        # Missing/unavailable dashboard config is not an invitation to
        # recreate it or replace user content.
        _LOGGER.warning("Unable to inspect existing dashboard %s", path)
        return False
    if not isinstance(current, dict):
        return False
    views = current.get("views")
    if not isinstance(views, list) or not views:
        return False
    home = views[0]
    if not isinstance(home, dict) or home.get("cards") != legacy[path]:
        return False
    if home.get("type") == "panel":
        return False

    updated = deepcopy(current)
    first = updated["views"][0]
    first.pop("panel", None)
    first["type"] = "panel"
    first["cards"] = [{
        "type": "custom:family-hub-overview-card",
        "default_view": "week",
        **({"read_only": True} if path == "family-hub-wall" else {}),
    }]
    await dashboard.async_save(updated)
    _LOGGER.info("Upgraded pre-release Family Hub %s to unified view", path)
    return True


async def _ensure_stock_planning_recipes(dashboard):
    """Add Recipes & Pantry only to the recognizable pre-release Planning view.

    Existing user-edited card orders, additional custom cards and unrelated
    Lovelace dashboards are untouched. Running this twice is idempotent.
    """
    try:
        config = await dashboard.async_load(False)
    except (ValueError, OSError):
        return False
    if not isinstance(config, dict):
        return False
    template = next(
        view for view in family_dashboard()["views"] if view["path"] == "planning"
    )
    expected = template["cards"]
    old_stock = [
        card for card in expected
        if card["type"] != "custom:family-hub-recipes-card"
    ]
    view = next(
        (v for v in config.get("views", []) if v.get("path") == "planning"),
        None,
    )
    if view is None or view.get("cards") != old_stock:
        return False
    modified = deepcopy(config)
    current = next(
        v for v in modified["views"] if v.get("path") == "planning"
    )
    current["cards"] = deepcopy(expected)
    await dashboard.async_save(modified)
    _LOGGER.info("Added Recipes & Pantry to stock Family Hub Planning view")
    return True


async def async_ensure_dashboards(hass, members):
    """Create missing shared/member dashboards and return their count.

    This function may run repeatedly. Recognized early stock home/wall layouts
    upgrade in place, while customized and independent views stay unchanged.
    Failures writing a newly created dashboard are rolled back.
    Member dashboard creation uses current stored member IDs, not sample data.
    """
    if getattr(getattr(hass, "config", None), "recovery_mode", False):
        _LOGGER.info("Not creating Family Hub dashboards in recovery mode")
        return 0

    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None:
        raise RuntimeError("Lovelace has not finished setting up")

    collection = _live_dashboard_collection(hass)
    requested = templates_for_members(members)
    entities = set()
    if hasattr(hass, "states"):
        from homeassistant.helpers import entity_registry
        entities.update(hass.states.async_entity_ids())
        # On cold boot alarm and camera platforms may still be starting.
        entities.update(entry.entity_id for entry in entity_registry.async_get(hass).entities.values()
                        if not entry.disabled and not entry.hidden_by)
    tablet = {"url_path": "family-hub-tablet", "title": "Family Tablet",
              "icon": "mdi:tablet-dashboard", "config": tablet_dashboard(members, entities)}
    templates = [requested["family"], requested["wall"], tablet, *requested["members"]]

    lock = hass.data.setdefault(_DASHBOARD_LOCK_KEY, asyncio.Lock())
    created_count = 0
    async with lock:
        # The live collection is already loaded and connected to HA's
        # dashboard-change listeners and sidebar registration.
        existing = {item["url_path"] for item in collection.async_items()}
        for item in templates:
            path = item["url_path"]
            if (
                path in existing
                or path in lovelace.dashboards
                or frontend.async_panel_exists(hass, path)
            ):
                # Upgrade only known early stock home/wall layouts. Never
                # overwrite customized views, independent dashboards or
                # anything that does not match our old bundled template.
                if path in existing and path in lovelace.dashboards:
                    try:
                        await _upgrade_pre_release_layout(
                            path, lovelace.dashboards[path]
                        )
                        if path == "family-hub":
                            await _ensure_stock_planning_recipes(
                                lovelace.dashboards[path]
                            )
                    except Exception:
                        _LOGGER.exception(
                            "Unable to upgrade stock Family Hub view %s", path
                        )
                continue

            metadata = {
                "url_path": path,
                "title": item["title"],
                "icon": item["icon"],
                "require_admin": path in ("family-hub", "family-hub-tablet"),
                "show_in_sidebar": path in ("family-hub", "family-hub-tablet"),
            }
            created = await collection.async_create_item(metadata)
            try:
                # async_create_item notifies HA's Lovelace listener, which
                # populates this map with a storage-backed LovelaceConfig.
                dashboard = lovelace.dashboards[path]
                await dashboard.async_save(item["config"])
            except Exception:
                # Roll back only the dashboard we just created, so a transient
                # write failure can safely retry after the next setup.
                try:
                    await collection.async_delete_item(created["id"])
                except Exception:
                    _LOGGER.exception("Could not roll back dashboard %s", path)
                raise

            existing.add(path)
            created_count += 1
            _LOGGER.info("Created editable Family Hub dashboard %s", path)

    return created_count


async def async_ensure_dashboards_safely(hass, members):
    """Keep ordinary household operations usable if Lovelace is unavailable."""
    try:
        return await async_ensure_dashboards(hass, members)
    except Exception:
        _LOGGER.exception(
            "Could not finish automatic Family Hub dashboard setup. "
            "Existing dashboards and household data were left unchanged."
        )
        return 0

"""Exercise automatic dashboard setup against realistic HA collection behavior.

These fakes mirror Home Assistant's live dashboard collection: creating an
item immediately invokes the Lovelace listener, which registers a storage
dashboard in the live map. Nothing in these tests edits .storage files.
"""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.components import websocket_api
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.dashboard import (
    DashboardsCollection,
    DashboardsCollectionWebSocket,
)

from custom_components.family_hub import dashboard_manager


class FakeDashboard:
    """Storage dashboard whose configuration can be customized after setup."""

    def __init__(self, *, fail_save=False):
        self.saved = None
        self.fail_save = fail_save
        self.save_count = 0

    async def async_load(self, force=False):
        if self.saved is None:
            raise ValueError("Dashboard is not initialized")
        return deepcopy(self.saved)

    async def async_save(self, config):
        self.save_count += 1
        if self.fail_save:
            raise RuntimeError("Simulated storage write failure")
        self.saved = deepcopy(config)


class FakeCollection:
    """Fake collection that invokes HA's registered dashboard listener."""

    def __init__(self, lovelace, *, fail_save_path=None):
        self.lovelace = lovelace
        self.items = []
        self.created = []
        self.deleted = []
        self.fail_save_path = fail_save_path

    def async_items(self):
        return list(self.items)

    async def async_create_item(self, metadata):
        item = {"id": metadata["url_path"], **metadata}
        self.items.append(item)
        self.created.append(item)
        self.lovelace.dashboards[metadata["url_path"]] = FakeDashboard(
            fail_save=metadata["url_path"] == self.fail_save_path
        )
        return item

    async def async_delete_item(self, item_id):
        self.deleted.append(item_id)
        self.items = [item for item in self.items if item["id"] != item_id]
        self.lovelace.dashboards.pop(item_id, None)


def fake_hass(*, member_ids=(), fail_save_path=None):
    lovelace = SimpleNamespace(dashboards={})
    hass = SimpleNamespace(
        data={LOVELACE_DATA: lovelace},
        config=SimpleNamespace(recovery_mode=False),
    )
    collection = FakeCollection(lovelace, fail_save_path=fail_save_path)
    members = [
        {"id": member_id, "name": f"Generic Member {i}"}
        for i, member_id in enumerate(member_ids, 1)
    ]
    return hass, collection, members


@pytest.mark.asyncio
async def test_installation_creates_shared_dashboard_and_is_idempotent():
    hass, collection, _ = fake_hass()
    with (
        patch.object(dashboard_manager, "_live_dashboard_collection", return_value=collection),
        patch.object(dashboard_manager.frontend, "async_panel_exists", return_value=False),
    ):
        assert await dashboard_manager.async_ensure_dashboards(hass, []) == 3
        assert [item["url_path"] for item in collection.items] == ["family-hub", "family-hub-wall", "family-hub-tablet"]
        assert collection.items[2]["require_admin"] is True
        assert collection.items[2]["show_in_sidebar"] is True
        shared = collection.items[0]
        assert shared["require_admin"] is True
        assert shared["show_in_sidebar"] is True
        original = hass.data[LOVELACE_DATA].dashboards["family-hub"]
        assert original.saved["views"][0]["path"] == "home"

        # A user can edit their dashboard without an update resetting it.
        original.saved["views"][0]["title"] = "Customized by household"
        assert await dashboard_manager.async_ensure_dashboards(hass, []) == 0
        assert len(collection.created) == 3
        assert original.save_count == 1
        assert original.saved["views"][0]["title"] == "Customized by household"


@pytest.mark.asyncio
async def test_new_members_get_missing_dashboards_without_rewriting_existing():
    hass, collection, members = fake_hass(member_ids=("opaque-a", "opaque-b"))
    with (
        patch.object(dashboard_manager, "_live_dashboard_collection", return_value=collection),
        patch.object(dashboard_manager.frontend, "async_panel_exists", return_value=False),
    ):
        assert await dashboard_manager.async_ensure_dashboards(hass, members[:1]) == 4
        existing_paths = [item["url_path"] for item in collection.items]
        assert len(existing_paths) == 4
        first = hass.data[LOVELACE_DATA].dashboards[existing_paths[-1]]
        assert first.saved["views"][0]["cards"][0]["member_id"] == "opaque-a"
        assert await dashboard_manager.async_ensure_dashboards(hass, members) == 1
        assert len(collection.items) == 5
        assert first.save_count == 1
        created = collection.items[-1]
        assert created["show_in_sidebar"] is False
        assert created["require_admin"] is False


@pytest.mark.asyncio
async def test_collision_with_unowned_panel_or_existing_yaml_is_skipped():
    hass, collection, _ = fake_hass()
    hass.data[LOVELACE_DATA].dashboards["family-hub"] = FakeDashboard()
    with (
        patch.object(dashboard_manager, "_live_dashboard_collection", return_value=collection),
        patch.object(dashboard_manager.frontend, "async_panel_exists", return_value=True),
    ):
        assert await dashboard_manager.async_ensure_dashboards(hass, []) == 0
    assert collection.items == []


@pytest.mark.asyncio
async def test_failed_initial_save_rolls_back_only_the_new_dashboard():
    hass, collection, _ = fake_hass(fail_save_path="family-hub")
    with (
        patch.object(dashboard_manager, "_live_dashboard_collection", return_value=collection),
        patch.object(dashboard_manager.frontend, "async_panel_exists", return_value=False),
    ):
        with pytest.raises(RuntimeError, match="Simulated storage"):
            await dashboard_manager.async_ensure_dashboards(hass, [])
    assert collection.deleted == ["family-hub"]
    assert collection.items == []
    assert hass.data[LOVELACE_DATA].dashboards == {}


@pytest.mark.asyncio
async def test_recovery_mode_does_not_create_dashboards():
    hass, collection, _ = fake_hass()
    hass.config.recovery_mode = True
    assert await dashboard_manager.async_ensure_dashboards(hass, []) == 0
    assert collection.items == []


def test_live_collection_is_resolved_from_real_ha_websocket_handler():
    """Confirm lookup against Home Assistant's actual WebSocket registration."""
    # The production Lovelace integration registers a bound method on a
    # DashboardsCollectionWebSocket. We validate that exact registry shape.
    real_collection = object.__new__(DashboardsCollection)
    manager = DashboardsCollectionWebSocket(
        real_collection, "lovelace/dashboards", "dashboard", {}, {}
    )
    hass = SimpleNamespace(
        data={
            websocket_api.DOMAIN: {
                "lovelace/dashboards/list": (manager.ws_list_item, None)
            }
        }
    )
    assert dashboard_manager._live_dashboard_collection(hass) is real_collection


@pytest.mark.asyncio
async def test_stock_pre_release_dashboards_upgrade_without_removing_other_views():
    """An early dev build must receive the new full-width command center."""
    hass, collection, _ = fake_hass()
    with (
        patch.object(dashboard_manager, "_live_dashboard_collection", return_value=collection),
        patch.object(dashboard_manager.frontend, "async_panel_exists", return_value=False),
    ):
        await dashboard_manager.async_ensure_dashboards(hass, [])
        first = hass.data[LOVELACE_DATA].dashboards["family-hub"]
        wall = hass.data[LOVELACE_DATA].dashboards["family-hub-wall"]

        # Recreate the exact stock templates from before the redesign.
        first.saved["views"][0].pop("type", None)
        first.saved["views"][0]["cards"] = [
            {"type": "custom:family-hub-overview-card"},
            {"type": "custom:family-hub-announcements-card"},
            {"type": "custom:family-hub-weather-card"},
        ]
        wall.saved["views"][0].pop("type", None)
        wall.saved["views"][0]["cards"] = [
            {"type": "custom:family-hub-overview-card"},
            {"type": "custom:family-hub-weather-card"},
        ]
        # An extra user-added planning view must remain unchanged.
        first.saved["views"][1]["title"] = "Edited planning"
        assert await dashboard_manager.async_ensure_dashboards(hass, []) == 0

        assert first.saved["views"][0]["type"] == "panel"
        assert first.saved["views"][0]["cards"] == [{
            "type": "custom:family-hub-overview-card",
            "default_view": "week",
        }]
        assert first.saved["views"][1]["title"] == "Edited planning"
        assert wall.saved["views"][0]["type"] == "panel"
        assert wall.saved["views"][0]["cards"][0]["read_only"] is True
        assert first.save_count == 2
        assert wall.save_count == 2
        # A second startup does not rewrite or reset the new layout.
        assert await dashboard_manager.async_ensure_dashboards(hass, []) == 0
        assert first.save_count == 2


@pytest.mark.asyncio
async def test_customized_home_and_wall_views_are_not_overwritten():
    hass, collection, _ = fake_hass()
    with (
        patch.object(dashboard_manager, "_live_dashboard_collection", return_value=collection),
        patch.object(dashboard_manager.frontend, "async_panel_exists", return_value=False),
    ):
        await dashboard_manager.async_ensure_dashboards(hass, [])
        home = hass.data[LOVELACE_DATA].dashboards["family-hub"]
        wall = hass.data[LOVELACE_DATA].dashboards["family-hub-wall"]
        home.saved["views"][0]["cards"] = [
            {"type": "custom:family-hub-overview-card", "custom_option": True},
        ]
        wall.saved["views"][0]["cards"] = [{"type": "markdown", "content": "Custom"}]
        before_home = deepcopy(home.saved)
        before_wall = deepcopy(wall.saved)
        await dashboard_manager.async_ensure_dashboards(hass, [])
        assert home.saved == before_home
        assert wall.saved == before_wall
        assert home.save_count == 1
        assert wall.save_count == 1


@pytest.mark.asyncio
async def test_add_recipes_to_stock_planning_only_and_never_override_custom_cards():
    """Install card into older dev Planning layout without changing household edits."""
    hass, collection, _ = fake_hass()
    with (
        patch.object(dashboard_manager, "_live_dashboard_collection", return_value=collection),
        patch.object(dashboard_manager.frontend, "async_panel_exists", return_value=False),
    ):
        await dashboard_manager.async_ensure_dashboards(hass, [])
        dashboard = hass.data[LOVELACE_DATA].dashboards["family-hub"]
        planning = next(v for v in dashboard.saved["views"]
                        if v["path"] == "planning")
        planning["cards"] = [
            card for card in planning["cards"]
            if card["type"] != "custom:family-hub-recipes-card"
        ]
        assert await dashboard_manager.async_ensure_dashboards(hass, []) == 0
        assert sum(
            card["type"] == "custom:family-hub-recipes-card"
            for card in planning["cards"]
        ) == 0  # Old in-memory dict was replaced, not mutated.
        new_planning = next(v for v in dashboard.saved["views"]
                            if v["path"] == "planning")
        assert sum(c["type"] == "custom:family-hub-recipes-card"
                   for c in new_planning["cards"]) == 1
        saved_count = dashboard.save_count
        await dashboard_manager.async_ensure_dashboards(hass, [])
        assert dashboard.save_count == saved_count

        # A custom card or a user-defined order prevents stock migration.
        new_planning["cards"] = [
            card for card in new_planning["cards"]
            if card["type"] != "custom:family-hub-recipes-card"
        ]
        new_planning["cards"].append({
            "type": "markdown", "content": "User customized"
        })
        await dashboard_manager.async_ensure_dashboards(hass, [])
        assert new_planning["cards"][-1]["type"] == "markdown"
        assert dashboard.save_count == saved_count

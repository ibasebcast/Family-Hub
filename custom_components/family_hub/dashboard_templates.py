"""Editable Lovelace dashboard starter layouts.

Templates are built from generic card definitions. Household names and member
IDs enter the configuration only at runtime and are never bundled as samples.
Once installed, Home Assistant owns the dashboards and users may edit them.
"""

from hashlib import sha256


def family_dashboard():
    """Return the administrator's shared-family dashboard configuration."""
    return {
        "title": "Family Hub",
        "views": [
            {
                "title": "Home",
                "path": "home",
                "icon": "mdi:home-heart",
                # One full-width surface replaces the former card stack.
                "type": "panel",
                "cards": [
                    {"type": "custom:family-hub-overview-card",
                     "default_view": "week"},
                ],
            },
            {
                "title": "Planning",
                "path": "planning",
                "icon": "mdi:calendar-month",
                "cards": [
                    {"type": "custom:family-hub-calendar-card"},
                    {"type": "custom:family-hub-meals-card"},
                    {"type": "custom:family-hub-shopping-card"},
                    {"type": "custom:family-hub-recipes-card"},
                    {"type": "custom:family-hub-routines-card"},
                    {"type": "custom:family-hub-custody-card"},
                    {"type": "custom:family-hub-reminders-card"},
                    # Detail widgets remain reachable for advanced planning.
                    # The new Home view does not need to stack these cards.
                    {"type": "custom:family-hub-announcements-card"},
                    {"type": "custom:family-hub-weather-card"},
                ],
            },
            {
                "title": "Approvals",
                "path": "approvals",
                "icon": "mdi:check-decagram",
                "cards": [
                    {"type": "custom:family-hub-approvals-card"},
                    {"type": "custom:family-hub-rewards-queue-card"},
                ],
            },
            {
                "title": "Manage",
                "path": "manage",
                "icon": "mdi:cog-outline",
                "cards": [
                    {"type": "custom:family-hub-manage-card"},
                    {"type": "custom:family-hub-backup-card"},
                ],
            },
        ],
    }


def wall_dashboard():
    """Read-only dashboard for explicitly authorized family-display accounts.

    Household controls and administrative screens are intentionally omitted.
    The WebSocket API returns only the display-safe household snapshot.
    """
    return {
        "title": "Family Hub Display",
        "views": [
            {
                "title": "Today",
                "path": "today",
                "icon": "mdi:home-heart",
                # A landscape tablet uses the entire view for the same
                # calendar-first interface, with mutations disabled.
                "type": "panel",
                "cards": [
                    {"type": "custom:family-hub-overview-card",
                     "default_view": "week", "read_only": True},
                ],
            },
            {
                "title": "Calendar",
                "path": "calendar",
                "icon": "mdi:calendar-month",
                "cards": [
                    {"type": "custom:family-hub-calendar-card", "read_only": True},
                ],
            },
        ],
    }


def member_dashboard(member):
    """Return an individual dashboard with an explicitly scoped member ID."""
    member_id = member["id"]
    return {
        "title": "My Family Hub",
        "views": [
            {
                "title": "My Day",
                "path": "my-day",
                "icon": "mdi:checkbox-marked-circle-outline",
                "cards": [
                    {"type": "custom:family-hub-member-card", "member_id": member_id},
                    {"type": "custom:family-hub-routines-card", "member_id": member_id},
                    {"type": "custom:family-hub-custody-card", "member_id": member_id},
                    {"type": "custom:family-hub-reminders-card", "member_id": member_id},
                ],
            },
            {
                "title": "My Room",
                "path": "my-room",
                "icon": "mdi:bed-outline",
                "cards": [
                    {"type": "custom:family-hub-room-card", "member_id": member_id},
                ],
            },
        ],
    }


def templates_for_members(members):
    """Prepare stable, collision-resistant dashboard paths for stored members."""
    dashboards = []
    for member in members:
        # The member ID may be user-provided. Hash it to make a safe URL suffix
        # without revealing the raw stored identifier in the dashboard URL.
        suffix = sha256(member["id"].encode("utf-8")).hexdigest()[:16]
        dashboards.append({
            "url_path": f"family-hub-member-{suffix}",
            "title": f"Family Hub: {member['name']}",
            "icon": "mdi:account-heart",
            "config": member_dashboard(member),
        })
    return {
        "family": {
            "url_path": "family-hub",
            "title": "Family Hub",
            "icon": "mdi:home-heart",
            "config": family_dashboard(),
        },
        "wall": {
            "url_path": "family-hub-wall",
            "title": "Family Hub Display",
            "icon": "mdi:monitor-dashboard",
            "config": wall_dashboard(),
        },
        "members": dashboards,
    }


def tablet_dashboard(members, entities=()):
    """Build a parent-operated tablet from local profiles and HA entities."""
    def card(name, **options):
        return {"type": f"custom:family-hub-{name}-card", **options}

    def view(title, path, *cards):
        return {"title": title, "path": path, "cards": list(cards)}

    people = []
    for member in members:
        if member.get("role", "child") != "child":
            continue
        suffix = sha256(member["id"].encode()).hexdigest()[:16]
        personal = member_dashboard(member)["views"][0]["cards"]
        people.append(view(member["name"], "day-" + suffix, *personal))

    security = []
    for entity in sorted(entities):
        if entity.startswith("alarm_control_panel."):
            security.append({"type": "alarm-panel", "entity": entity,
                             "states": ["arm_home", "arm_away"]})
        elif entity.startswith("lock."):
            security.append({"type": "tile", "entity": entity,
                             "icon_tap_action": {"action": "more-info"}})
        elif entity.startswith("camera."):
            security.append({"type": "picture-entity", "entity": entity,
                             "show_state": False})
    if not any(c["type"] == "alarm-panel" for c in security):
        security.insert(0, {"type": "markdown", "content":
                            "No alarm panel detected at setup. Add an Alarm Panel card here."})
    pages = [
        view("Chores", "chores", card("manage", default_tab="chores")),
        view("Approvals", "approvals", card("approvals"), card("rewards-queue")),
        *people,
        view("Security", "security", *security),
        view("Shopping", "shopping", card("shopping")),
        view("Pantry", "pantry", card("recipes", default_tab="pantry")),
        view("Meals", "meals", card("meals"), card("recipes")),
        view("Routines", "routines", card("routines"), card("custody")),
        view("Rewards", "rewards", card("manage", default_tab="rewards")),
        view("Calendar", "calendar", card("calendar")),
    ]
    icons = {"chores": "clipboard-check-outline", "approvals": "check-decagram",
             "security": "shield-home", "shopping": "cart-outline",
             "pantry": "food-apple-outline", "meals": "silverware-fork-knife",
             "routines": "repeat", "rewards": "gift-outline", "calendar": "calendar"}
    grid = {"type": "grid", "columns": 3, "square": False, "cards": [
        {"type": "button", "name": page["title"], "icon_height": "36px",
         "icon": "mdi:" + icons.get(page["path"], "account-circle"),
         "tap_action": {"action": "navigate",
                        "navigation_path": "/family-hub-tablet/" + page["path"]}}
        for page in pages
    ]}
    home = view("Today", "today", grid, card("overview", default_view="day"),
                card("weather"))
    return {"title": "Family Tablet", "views": [home, *pages]}

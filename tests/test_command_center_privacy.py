"""Wall display may show shared visual summaries but never private records."""

from copy import deepcopy

from custom_components.family_hub.api import _display_state
from custom_components.family_hub.storage import empty_household


def test_explicit_wall_projection_keeps_shared_tasks_without_private_audit_data():
    household = empty_household()
    household["members"] = [{
        "id": "generic-member", "name": "Generic Member", "role": "child",
        "color": "#318ce7", "ha_user_id": "sensitive-account-id",
    }]
    household["chores"] = [{
        "id": "chore-1", "title": "Generic task",
        "assignee_ids": ["generic-member"], "points": 12,
        "recurrence": "daily", "approval_required": True,
        "description": "Private detail", "rotation_days": None,
        "rotation_start": None,
    }]
    household["completions"] = [
        {"id": "approved-id", "chore_id": "chore-1",
         "member_id": "generic-member", "period": "2026-11-29",
         "status": "approved", "reviewed_by": "secret-approver"},
        {"id": "pending-id", "chore_id": "chore-1",
         "member_id": "generic-member", "period": "2026-11-28",
         "status": "pending", "reviewed_by": None},
    ]
    household["routines"] = [{
        "id": "routine-1", "title": "Morning routine",
        "member_ids": ["generic-member"],
        "steps": [{"id": "step-1", "title": "Generic step"}],
        "created_at": "2026-11-29T08:00:00Z",
    }]
    household["routine_completions"] = [{
        "id": "private-completion", "routine_id": "routine-1",
        "step_id": "step-1", "member_id": "generic-member",
        "day": "2026-11-29", "created_at": "2026-11-29T08:00:00Z",
    }]
    household["rewards"] = [{
        "id": "reward-1", "title": "Generic reward", "cost": 50,
        "description": "Private reward notes",
    }]
    household["events"] = [{
        "id": "event-1", "title": "Shared event",
        "starts_at": "2026-11-29T09:00:00+00:00",
        "ends_at": "2026-11-29T10:00:00+00:00",
        "member_ids": ["generic-member"], "notes": "Private event details",
    }]
    household["settings"]["display_user_ids"] = ["allowed-display"]
    original = deepcopy(household)

    display = _display_state(household)
    assert display["members"] == [{
        "id": "generic-member", "name": "Generic Member",
        "role": "child", "color": "#318ce7",
    }]
    assert display["chores"][0]["title"] == "Generic task"
    assert display["completions"] == [{
        "chore_id": "chore-1", "member_id": "generic-member",
        "period": "2026-11-29", "status": "approved",
    }]
    assert display["routines"][0]["steps"][0]["title"] == "Generic step"
    assert display["routine_completions"] == [{
        "routine_id": "routine-1", "step_id": "step-1",
        "member_id": "generic-member", "day": "2026-11-29",
    }]
    assert display["rewards"] == [{
        "id": "reward-1", "title": "Generic reward", "cost": 50,
    }]
    assert display["events"][0]["member_ids"] == ["generic-member"]

    serialized = repr(display)
    for private_value in (
        "sensitive-account-id", "secret-approver", "Private detail",
        "Private reward notes", "Private event details",
        "private-completion", "allowed-display", "pending-id",
    ):
        assert private_value not in serialized
    assert household == original

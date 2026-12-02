"""Regression coverage for chore schedules and balanced assignments."""
from datetime import date, timedelta

import pytest

from custom_components.family_hub.chore_schedule import (
    change_chore_schedule, due_assignments, schedule_status,
)
from custom_components.family_hub.household import claim_chore


def household():
    return {"members": [{"id": m} for m in ("a", "b", "c")],
            "chores": [{"id": str(i), "title": "Task", "points": 10,
                        "assignee_ids": ["a", "b", "c"], "recurrence": "daily",
                        "rotation_days": 1, "rotation_start": "2026-11-30",
                        "approval_required": False} for i in range(6)],
            "completions": [], "transactions": []}


def test_balanced_daily_rotations():
    data = household()
    first = date(2026, 11, 30)
    assignments = due_assignments(data, first)
    assert list(assignments.values()).count(["a"]) == 2
    assert list(assignments.values()).count(["b"]) == 2
    assert list(assignments.values()).count(["c"]) == 2
    tomorrow = due_assignments(data, first + timedelta(days=1))
    assert all(assignments[k] != tomorrow[k] for k in assignments)
    assert due_assignments(data, first + timedelta(days=3)) == assignments


def test_skip_and_shift_are_distinct():
    start = date(2026, 11, 30)
    data = change_chore_schedule(household(), action="configure", day=start,
                                 anchor=start.isoformat(), weeks=2, weekdays=list(range(7)))
    assert schedule_status(data, start) == "active"
    assert schedule_status(data, start + timedelta(days=7)) == "off"
    skipped = change_chore_schedule(data, action="skip", day=start)
    assert not due_assignments(skipped, start)
    assert schedule_status(skipped, start + timedelta(days=14)) == "active"
    shifted = change_chore_schedule(data, action="forward", day=start)
    assert schedule_status(shifted, start) == "off"
    assert schedule_status(shifted, start + timedelta(days=7)) == "active"
    restored = change_chore_schedule(shifted, action="backward", day=start)
    assert schedule_status(restored, start) == "active"


def test_pause_resumes_rotation_and_preserves_data():
    start = date(2026, 11, 30)
    data = household()
    before = due_assignments(data, start)
    paused = change_chore_schedule(data, action="pause", day=start + timedelta(days=1))
    assert due_assignments(paused, start + timedelta(days=6)) == {}
    resumed = change_chore_schedule(paused, action="resume", day=start + timedelta(days=7))
    assert due_assignments(resumed, start + timedelta(days=7)) == due_assignments(data, start + timedelta(days=1))
    assert due_assignments(resumed, start) == before
    assert resumed["chores"] == data["chores"]
    assert resumed["transactions"] == data["transactions"]
    with pytest.raises(ValueError, match="not scheduled"):
        claim_chore(paused, chore_id="0", member_id="a", day=start + timedelta(days=2))


def test_timed_pause_and_weekdays():
    start = date(2026, 11, 30)
    data = change_chore_schedule(household(), action="configure", day=start,
                                 anchor=start.isoformat(), weeks=1, weekdays=[0, 2])
    assert schedule_status(data, start + timedelta(days=1)) == "off"
    data = change_chore_schedule(data, action="pause", day=start, until="2026-12-02")
    assert schedule_status(data, start) == "paused"
    assert schedule_status(data, date(2026, 12, 2)) == "active"


def test_mixed_eligibility_and_legacy_schedule():
    data = household()
    data["chores"][0]["assignee_ids"] = ["a", "b"]
    data["chores"][0]["points"] = 30
    data["chores"][1]["schedule"] = {"mode": "household"}
    assignments = due_assignments(data, date(2026, 11, 30))
    assert assignments["0"][0] in ("a", "b")
    assert {ids[0] for ids in assignments.values()} == {"a", "b", "c"}
    assert assignments["0"] != assignments["1"]


def test_independent_and_custody_calendars():
    start = date(2026, 11, 30)
    data = household()
    data["rotations"] = [{"id": "r", "starts_on": start.isoformat(),
                          "households": ["A", "B"], "days_per_block": 7,
                          "member_ids": ["a", "b", "c"]}]
    data["chores"][0]["schedule"] = {"mode": "custody", "rotation_id": "r", "household": "A"}
    data["chores"][1]["schedule"] = {"mode": "custom", "anchor": start.isoformat(),
                                     "weeks": 1, "weekdays": [0]}
    data["chores"][2]["schedule"] = {"mode": "monthly", "day_of_month": 1}
    data["chores"][3]["schedule"] = {"mode": "dates", "dates": ["2026-12-02"]}
    data["chores"][4]["schedule"] = {"mode": "always"}
    data = change_chore_schedule(data, action="configure", day=start,
                                 anchor="2026-12-07", weeks=2, weekdays=list(range(7)))
    assert set(due_assignments(data, start)) == {"0", "1", "4"}
    assert set(due_assignments(data, start + timedelta(days=1))) == {"0", "2", "4"}
    assert set(due_assignments(data, start + timedelta(days=2))) == {"0", "3", "4"}
    assert "0" not in due_assignments(data, start + timedelta(days=7))
    assert not due_assignments(change_chore_schedule(data, action="pause", day=start), start)


def test_shift_weekly_and_skip_future_week():
    start = date(2026, 11, 30)
    data = household()
    shifted = change_chore_schedule(data, action="forward", day=start)
    assert schedule_status(shifted, start) == "off"
    assert schedule_status(shifted, start + timedelta(days=7)) == "active"
    skipped = change_chore_schedule(data, action="skip", day=start, week_of="2026-12-14")
    assert schedule_status(skipped, start) == "active"
    assert schedule_status(skipped, start + timedelta(days=14)) == "skipped"
    assert schedule_status(skipped, start + timedelta(days=21)) == "active"


def test_completed_weekly_rotation_cannot_be_claimed_by_second_member():
    start = date(2026, 11, 30)
    data = household()
    data["chores"][0]["recurrence"] = "weekly"
    owner = due_assignments(data, start)["0"][0]
    data = claim_chore(data, chore_id="0", member_id=owner, day=start)
    assert due_assignments(data, start + timedelta(days=1))["0"] == [owner]
    other = next(m for m in ("a", "b", "c") if m != owner)
    with pytest.raises(ValueError, match="another member"):
        claim_chore(data, chore_id="0", member_id=other, day=start + timedelta(days=1))
    with pytest.raises(ValueError, match="already been claimed"):
        claim_chore(data, chore_id="0", member_id=owner, day=start + timedelta(days=1))

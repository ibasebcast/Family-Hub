"""Household chore scheduling and deterministic, staggered rotation.

Schedule changes take effect on a local calendar day. Past rules and pause
intervals are retained so skipped days do not advance rotation counters.
"""
from copy import deepcopy
from datetime import date, timedelta
import json

from .custody import household_for_day

from .schedules import period_key

ONE_DAY = timedelta(days=1)


def _day(value):
    return value if isinstance(value, date) else date.fromisoformat(value)


def _monday(day):
    return day - timedelta(days=day.weekday())


def _schedule(data):
    return data.get("chore_schedule", {})


def _rule(data, day):
    rules = [r for r in _schedule(data).get("rules", [])
             if _day(r["effective"]) <= day]
    return max(rules, key=lambda r: r["effective"]) if rules else {
        "anchor": "1970-01-05", "weeks": 1, "weekdays": list(range(7))
    }


def schedule_status(data, day):
    """Return a reason for an inactive day, or active."""
    day = _day(day)
    for interval in _schedule(data).get("pauses", []):
        if _day(interval["start"]) <= day and (
            not interval["end"] or day < _day(interval["end"])
        ):
            return interval["kind"]
    rule = _rule(data, day)
    weeks = (_monday(day) - _monday(_day(rule["anchor"]))).days // 7
    if weeks % rule["weeks"] or day.weekday() not in rule["weekdays"]:
        return "off"
    return "active"


def change_chore_schedule(data, *, action, day, anchor=None, weeks=None,
                          weekdays=None, until=None):
    """Admin controls; all changes preserve previously recorded history.

    Resume closes a pause, skip is a one-week exception, and shift changes
    the future recurring phase without changing the dates of old claims.
    An end date is exclusive, so chores are due again on that date.
    """
    day = _day(day)
    result = deepcopy(data)
    schedule = result.setdefault("chore_schedule", {})
    rules = schedule.setdefault("rules", [])
    pauses = schedule.setdefault("pauses", [])
    today = day.isoformat()
    if action in ("configure", "forward", "backward"):
        rule = dict(_rule(result, day))
        if action == "configure":
            if anchor is None or type(weeks) is not int or not 1 <= weeks <= 52:
                raise ValueError("Choose an active week and interval of 1 to 52 weeks")
            if not isinstance(weekdays, list) or not weekdays or any(
                type(d) is not int or not 0 <= d <= 6 for d in weekdays
            ):
                raise ValueError("Select at least one valid weekday")
            rule.update(anchor=_monday(_day(anchor)).isoformat(), weeks=weeks,
                        weekdays=sorted(set(weekdays)))
        else:
            offset = 7 if action == "forward" else -7
            rule["anchor"] = (_day(rule["anchor"]) + timedelta(days=offset)).isoformat()
        rule["effective"] = today
        rules[:] = [r for r in rules if r["effective"] != today]
        rules.append(rule)
    elif action == "pause":
        end = _day(until) if until else None
        if end is not None and end <= day:
            raise ValueError("Resume date must be in the future")
        if any(p["kind"] == "paused" and _day(p["start"]) <= day and
               (not p["end"] or day < _day(p["end"])) for p in pauses):
            raise ValueError("Chores are already paused")
        pauses.append({"kind": "paused", "start": today,
                       "end": end.isoformat() if end else None})
    elif action == "resume":
        for p in pauses:
            if p["kind"] == "paused" and _day(p["start"]) <= day and (
                not p["end"] or day < _day(p["end"])
            ):
                p["end"] = today
    elif action == "skip":
        end = (_monday(day) + timedelta(days=7)).isoformat()
        if not any(p["kind"] == "skipped" and p["start"] == today and
                   p["end"] == end for p in pauses):
            pauses.append({"kind": "skipped", "start": today, "end": end})
    else:
        raise ValueError("Unknown chore schedule action")
    return result


def validate_chore_schedule(schedule, data=None):
    """Validate independent schedules without changing legacy chore records."""
    if schedule is None:
        return
    if not isinstance(schedule, dict):
        raise ValueError("Chore schedule must be an object")
    mode = schedule.get("mode", "household")
    if mode not in ("household", "always", "custom", "monthly", "dates", "custody"):
        raise ValueError("Invalid chore schedule mode")
    if mode == "custom":
        _day(schedule["anchor"])
        weeks = schedule.get("weeks", 1)
        weekdays = schedule.get("weekdays", list(range(7)))
        if type(weeks) is not int or not 1 <= weeks <= 52:
            raise ValueError("Invalid chore week interval")
        if not isinstance(weekdays, list) or not weekdays or any(
            type(d) is not int or not 0 <= d <= 6 for d in weekdays
        ):
            raise ValueError("Select valid chore weekdays")
    elif mode == "monthly":
        n = schedule.get("day_of_month")
        if type(n) is not int or not 1 <= n <= 31:
            raise ValueError("Choose a day of the month from 1 to 31")
    elif mode == "dates":
        dates = schedule.get("dates")
        if not isinstance(dates, list) or not dates:
            raise ValueError("Choose at least one chore date")
        for value in dates:
            _day(value)
    elif mode == "custody" and data is not None:
        rotation = next((r for r in data.get("rotations", [])
                         if r["id"] == schedule.get("rotation_id")), None)
        if rotation is None or schedule.get("household") not in rotation["households"]:
            raise ValueError("Select an existing household rotation and label")


def is_chore_due(data, chore, day):
    """Apply the global pause and then the chore's selected calendar."""
    day = _day(day)
    status = schedule_status(data, day)
    if status in ("paused", "skipped"):
        return False
    schedule = chore.get("schedule") or {}
    mode = schedule.get("mode", "household")
    if mode == "household":
        return status == "active"
    if mode == "always":
        return True
    if mode == "custom":
        weeks = (_monday(day) - _monday(_day(schedule["anchor"]))).days // 7
        return (weeks % schedule.get("weeks", 1) == 0
                and day.weekday() in schedule.get("weekdays", list(range(7))))
    if mode == "monthly":
        return day.day == schedule["day_of_month"]
    if mode == "dates":
        return day.isoformat() in schedule["dates"]
    if mode == "custody":
        rotation = next((r for r in data.get("rotations", [])
                         if r["id"] == schedule.get("rotation_id")), None)
        return bool(rotation and household_for_day(rotation, day) == schedule.get("household"))
    return False


def _active_elapsed(data, anchor, day, chore):
    """Count active days from anchor, supporting dates before the anchor.

    Legacy households without schedule changes retain ordinary elapsed days.
    """
    if not _schedule(data) and (chore.get("schedule") or {}).get("mode", "household") in ("household", "always"):
        return (day - anchor).days
    start, end = sorted((anchor, day))
    count = 0
    while start < end:
        count += is_chore_due(data, chore, start)
        start += ONE_DAY
    return count if day >= anchor else -count


def _rotation_offsets(chores):
    """Balance equivalent rotations by total points, then chore count.

    Stable IDs break ties. Chores with identical member sets, anchors and
    rotation lengths share a cohort, so each starts at a different offset
    when possible and retains that offset across successive blocks.
    """
    groups = {}
    for chore in chores:
        if chore.get("rotation_days") and chore.get("rotation_start") and chore["assignee_ids"]:
            key = (tuple(chore["assignee_ids"]), chore["rotation_start"],
                   chore["rotation_days"], json.dumps(chore.get("schedule") or {}, sort_keys=True))
            groups.setdefault(key, []).append(chore)
    offsets = {}
    for (members, _, _, _), group in groups.items():
        loads = [0] * len(members)
        counts = [0] * len(members)
        for chore in sorted(group, key=lambda c: (-c.get("points", 0), c["id"])):
            index = min(range(len(members)), key=lambda i: (loads[i], counts[i], i))
            offsets[chore["id"]] = index
            loads[index] += max(1, chore.get("points", 0))
            counts[index] += 1
    return offsets


def due_assignments(data, day):
    """Return a map of due chore IDs to eligible member IDs for one day.

    Completed or pending rotating occurrences retain their original owner
    for the period, even when an administrator edits the schedule later.
    """
    day = _day(day)
    if schedule_status(data, day) in ("paused", "skipped"):
        return {}
    chores = data.get("chores", [])
    offsets = _rotation_offsets(chores)
    elapsed = {}
    due = {}
    for chore in chores:
        ids = chore.get("assignee_ids", [])
        if not ids or not is_chore_due(data, chore, day):
            continue
        if chore["id"] in offsets:
            anchor = _day(chore["rotation_start"])
            cache_key = (anchor, json.dumps(chore.get("schedule") or {}, sort_keys=True))
            if cache_key not in elapsed:
                elapsed[cache_key] = _active_elapsed(data, anchor, day, chore)
            index = (elapsed[cache_key] // chore["rotation_days"] + offsets[chore["id"]]) % len(ids)
            period = period_key(chore.get("recurrence", "daily"), day)
            claimed = next((c for c in data.get("completions", [])
                            if c["chore_id"] == chore["id"] and c["period"] == period
                            and c["status"] not in ("rejected", "undone")), None)
            if claimed and claimed["member_id"] not in ids:
                continue
            ids = [claimed["member_id"] if claimed else ids[index]]
        due[chore["id"]] = ids
    return due


def schedule_preview(data, day, days=28):
    """Authoritative preview; clients never have to duplicate rotation math."""
    day = _day(day)
    start = _monday(day)
    return [{"day": (start + timedelta(days=i)).isoformat(),
             "status": schedule_status(data, start + timedelta(days=i)),
             "assignments": due_assignments(data, start + timedelta(days=i))}
            for i in range(days)]


def schedule_summary(data, day):
    day = _day(day)
    return {**_rule(data, day), "status": schedule_status(data, day),
            "today": day.isoformat(),
            "paused": any(p["kind"] == "paused" and _day(p["start"]) <= day
                          and (not p["end"] or day < _day(p["end"]))
                          for p in _schedule(data).get("pauses", []))}

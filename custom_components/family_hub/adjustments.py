"""Parent corrections and explicit one-period swaps. Call under the mutation lock."""
from copy import deepcopy
from datetime import date

from .chore_schedule import due_assignments
from .household import unclaim_chore
from .ledger import record_transaction
from .models import new_id, timestamp
from .schedules import period_key


def _find(data, key, record_id):
    for item in data[key]:
        if item["id"] == record_id:
            return item
    raise ValueError("Record no longer exists")


def _active(data, chore, period):
    return [c for c in data["completions"] if c["chore_id"] == chore["id"]
            and c["period"] == period and c["status"] in ("pending", "approved")]


def credit_chore(data, *, chore_id, member_id, work_date, day, actor, expected_points):
    """Explicit parent override for missed work even after schedule changes."""
    worked = date.fromisoformat(work_date)
    if worked > day:
        raise ValueError("Cannot credit future work")
    chore = _find(data, "chores", chore_id)
    _find(data, "members", member_id)
    if member_id not in chore["assignee_ids"] or chore["points"] != expected_points:
        raise ValueError("Check the assignment and point value, then refresh")
    period = period_key(chore["recurrence"], worked)
    if any(chore.get("rotation_days") or c["member_id"] == member_id
           for c in _active(data, chore, period)):
        raise ValueError("Already pending or approved. Review or strike the existing claim first.")
    result = deepcopy(data)
    entry = {"id": new_id(), "chore_id": chore_id, "member_id": member_id,
             "period": period, "status": "approved", "created_at": timestamp(),
             "reviewed_at": timestamp(), "reviewed_by": None,
             "work_date": worked.isoformat(), "manual": True}
    result["completions"].append(entry)
    result["transactions"] = record_transaction(result["transactions"], member_id,
        chore["points"], "chore_approved", entry["id"])
    result.setdefault("chore_audit", []).append({"action": "credit", "actor": actor,
        "at": timestamp(), "completion_id": entry["id"]})
    return result


def strike_chore(data, *, completion_id, day, actor):
    claim = _find(data, "completions", completion_id)
    result = unclaim_chore(data, completion_id=completion_id, member_id=claim["member_id"])
    result.setdefault("chore_audit", []).append({"action": "strike", "actor": actor,
        "at": timestamp(), "completion_id": completion_id})
    return result


def trade_chores(data, *, first, second, first_owner, second_owner, work_date, day, actor):
    when = date.fromisoformat(work_date)
    if when < day or first == second or first_owner == second_owner:
        raise ValueError("Choose two different owners and chores for today or later")
    a, b = (_find(data, "chores", key) for key in (first, second))
    frequency = a["recurrence"]
    if frequency not in ("daily", "weekly") or frequency != b["recurrence"]:
        raise ValueError("Trade daily for daily or weekly for weekly")
    period = period_key(frequency, when)
    due = due_assignments(data, when)
    for chore, owner, other in ((a, first_owner, second_owner), (b, second_owner, first_owner)):
        if (not chore.get("rotation_days") or due.get(chore["id"]) != [owner]
                or other not in chore["assignee_ids"] or _active(data, chore, period)
                or data.get("presence", {}).get(other) is False):
            raise ValueError("Check eligibility, presence and existing claims. Refresh before trading.")
    result = deepcopy(data)
    result.setdefault("chore_trades", []).append({"period": period, "recurrence": frequency,
        "owners": {first: second_owner, second: first_owner}, "at": timestamp(), "actor": actor})
    return result

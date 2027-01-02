from datetime import date, timedelta
import pytest
from custom_components.family_hub.adjustments import credit_chore, strike_chore, trade_chores
from custom_components.family_hub.chore_schedule import due_assignments
from custom_components.family_hub.household import add_chore, claim_chore
from custom_components.family_hub.storage import empty_household
from custom_components.family_hub.ledger import balance

DAY = date(2027, 1, 11)


def pair(recurrence="daily"):
    data = empty_household()
    data["members"] = [{"id": x} for x in ("a", "b")]
    for title in ("Sweep", "Vacuum"):
        data = add_chore(data, title=title, assignee_ids=["a","b"], points=15,
                         recurrence=recurrence, rotation_days=7, rotation_start=DAY.isoformat())
    first, second = data["chores"]
    owners = due_assignments(data, DAY)
    return data, dict(first=first["id"], second=second["id"], day=DAY, actor="parent",
        first_owner=owners[first["id"]][0], second_owner=owners[second["id"]][0],
        work_date=DAY.isoformat())


@pytest.mark.parametrize("frequency", ["daily","weekly"])
def test_trade_scope_and_stale_claims(frequency):
    data, args = pair(frequency)
    moved = trade_chores(data, **args)
    assert due_assignments(moved, DAY)[args["first"]] == [args["second_owner"]]
    tomorrow = DAY + timedelta(days=1)
    assert (due_assignments(moved, tomorrow) == due_assignments(data, tomorrow)) == (frequency == "daily")
    later = DAY + timedelta(days=7)
    assert due_assignments(moved, later) == due_assignments(data, later)
    with pytest.raises(ValueError):
        trade_chores(moved, **args)
    claimed = claim_chore(data, chore_id=args["first"], member_id=args["first_owner"], day=DAY)
    with pytest.raises(ValueError):
        trade_chores(claimed, **args)


def test_parent_correction():
    data, trade = pair()
    args = dict(chore_id=trade["first"], member_id=trade["first_owner"], actor="parent",
                work_date=DAY.isoformat(), day=DAY+timedelta(days=1), expected_points=15)
    paid = credit_chore(data, **args)
    with pytest.raises(ValueError):
        credit_chore(paid, **args)
    with pytest.raises(ValueError):
        credit_chore(data, **dict(args, day=DAY-timedelta(days=1)))
    paid["chores"][0]["points"] = 40
    strike = dict(completion_id=paid["completions"][0]["id"], day=args["day"], actor="parent")
    reversed_data = strike_chore(paid, **strike)
    assert balance(reversed_data["transactions"], args["member_id"]) == 0
    assert len(reversed_data["chore_audit"]) == 2
    with pytest.raises(ValueError):
        strike_chore(reversed_data, **strike)

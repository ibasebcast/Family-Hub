"""Behavior tests for the non-destructive household operation layer."""

from datetime import date
import pytest
from custom_components.family_hub.household import (
    add_member, add_chore, add_reward, claim_chore, unclaim_chore, review_chore, redeem_reward
)
from custom_components.family_hub.ledger import balance


def fresh():
    return {"members": [], "chores": [], "rewards": [], "completions": [],
            "transactions": [], "redemptions": []}


def test_claim_and_approval_awards_only_once():
    data = add_member(fresh(), name="Adult", role="adult")
    data = add_member(data, name="Child")
    adult, child = [m["id"] for m in data["members"]]
    data = add_chore(data, title="Example chore", assignee_ids=[child],
                     points=12, approval_required=True)
    chore_id = data["chores"][0]["id"]
    claimed = claim_chore(data, chore_id=chore_id, member_id=child, day=date(2026, 10, 25))
    assert balance(claimed["transactions"], child) == 0
    with pytest.raises(ValueError):
        claim_chore(claimed, chore_id=chore_id, member_id=child, day=date(2026, 10, 25))
    approved = review_chore(claimed, completion_id=claimed["completions"][0]["id"],
                            approver_id=adult, approved=True)
    assert balance(approved["transactions"], child) == 12
    with pytest.raises(ValueError):
        review_chore(approved, completion_id=claimed["completions"][0]["id"],
                     approver_id=adult, approved=True)
    assert balance(data["transactions"], child) == 0


def test_redemption_preserves_history():
    data = add_member(fresh(), name="Child")
    child = data["members"][0]["id"]
    data = add_chore(data, title="Example", assignee_ids=[child], points=20)
    data = claim_chore(data, chore_id=data["chores"][0]["id"],
                       member_id=child, day=date(2026, 10, 25))
    data = add_reward(data, title="Example reward", cost=15)
    result = redeem_reward(data, member_id=child, reward_id=data["rewards"][0]["id"])
    assert balance(result["transactions"], child) == 5
    assert len(result["redemptions"]) == 1
    assert balance(data["transactions"], child) == 20


def test_unknown_member_cannot_receive_assignment():
    with pytest.raises(ValueError):
        add_chore(fresh(), title="Example", assignee_ids=["missing"])


def test_undo_immediate_chore_restores_task_and_reverses_original_points():
    data = add_member(fresh(), name="Generic Member")
    member = data["members"][0]["id"]
    data = add_chore(data, title="Generic Task", assignee_ids=[member], points=15)
    chore_id = data["chores"][0]["id"]
    day = date(2026, 11, 30)
    claimed = claim_chore(data, chore_id=chore_id, member_id=member, day=day)
    completion_id = claimed["completions"][0]["id"]
    assert balance(claimed["transactions"], member) == 15

    # The chore may be edited between completion and undo. Reversal must
    # use the actual earned transaction rather than its current point value.
    changed = {**claimed, "chores": [
        {**claimed["chores"][0], "points": 90}
    ]}
    undone = unclaim_chore(changed, completion_id=completion_id, member_id=member)
    assert balance(undone["transactions"], member) == 0
    assert [t["amount"] for t in undone["transactions"]] == [15, -15]
    assert undone["transactions"][-1]["reason"] == "chore_undone"
    assert undone["transactions"][-1]["reference_id"] == completion_id
    assert undone["completions"][0]["status"] == "undone"
    assert undone["completions"][0]["undone_at"]
    assert claimed["completions"][0]["status"] == "approved"

    reclaimed = claim_chore(
        undone, chore_id=chore_id, member_id=member, day=day
    )
    assert reclaimed["completions"][-1]["status"] == "approved"
    assert balance(reclaimed["transactions"], member) == 90

    with pytest.raises(ValueError, match="cannot be undone"):
        unclaim_chore(undone, completion_id=completion_id, member_id=member)


def test_undo_pending_chore_does_not_create_any_point_transactions():
    data = add_member(fresh(), name="Generic Member")
    member = data["members"][0]["id"]
    data = add_chore(
        data, title="Generic Task", assignee_ids=[member],
        points=25, approval_required=True
    )
    day = date(2026, 11, 30)
    claim = claim_chore(
        data, chore_id=data["chores"][0]["id"], member_id=member, day=day
    )
    completion_id = claim["completions"][0]["id"]
    undone = unclaim_chore(claim, completion_id=completion_id, member_id=member)
    assert undone["transactions"] == []
    assert undone["completions"][0]["status"] == "undone"
    with pytest.raises(ValueError):
        review_chore(
            undone, completion_id=completion_id,
            approver_id=member, approved=True
        )
    again = claim_chore(
        undone, chore_id=data["chores"][0]["id"], member_id=member, day=day
    )
    assert again["completions"][-1]["status"] == "pending"


def test_undo_approved_review_reverses_awarded_credit_and_preserves_audit():
    data = add_member(fresh(), name="Generic Adult", role="adult")
    data = add_member(data, name="Generic Member")
    adult, member = [m["id"] for m in data["members"]]
    data = add_chore(
        data, title="Generic Task", assignee_ids=[member],
        points=12, approval_required=True
    )
    claim = claim_chore(
        data, chore_id=data["chores"][0]["id"],
        member_id=member, day=date(2026, 11, 30)
    )
    completion_id = claim["completions"][0]["id"]
    approved = review_chore(
        claim, completion_id=completion_id, approver_id=adult, approved=True
    )
    undone = unclaim_chore(approved, completion_id=completion_id, member_id=member)
    assert balance(undone["transactions"], member) == 0
    assert [t["reason"] for t in undone["transactions"]] == [
        "chore_approved", "chore_undone"
    ]
    assert undone["completions"][0]["reviewed_by"] == adult
    assert len(undone["completions"]) == 1


def test_undo_cannot_modify_another_members_completion():
    data = add_member(fresh(), name="Generic One")
    data = add_member(data, name="Generic Two")
    first, second = [m["id"] for m in data["members"]]
    data = add_chore(
        data, title="Generic Task", assignee_ids=[first], points=8
    )
    claimed = claim_chore(
        data, chore_id=data["chores"][0]["id"],
        member_id=first, day=date(2026, 11, 30)
    )
    with pytest.raises(ValueError, match="not found for this member"):
        unclaim_chore(
            claimed, completion_id=claimed["completions"][0]["id"],
            member_id=second
        )
    assert balance(claimed["transactions"], first) == 8

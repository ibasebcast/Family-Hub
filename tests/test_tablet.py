from datetime import date
from custom_components.family_hub.dashboard_templates import tablet_dashboard
from custom_components.family_hub.chore_actions import chore_report
from custom_components.family_hub.storage import empty_household


def test_tablet_links_and_scope():
    people = [{"id": str(i), "name": f"Member {i}"} for i in range(3)]
    people.append({"role": "adult", "id": "parent", "name": "Adult"})
    views = tablet_dashboard(people, ["alarm_control_panel.example", "lock.example"])["views"]
    pages = {v["path"]: v["cards"] for v in views}
    assert [v["cards"][0]["member_id"] for v in views if v["path"].startswith("day-")] == ["0","1","2"]
    assert pages["chores"][0]["default_tab"] == "chores"
    assert pages["pantry"][0]["default_tab"] == "pantry"
    assert pages["security"][0]["type"] == "alarm-panel"
    assert {button["tap_action"]["navigation_path"] for button in pages["today"][0]["cards"]} == {
        "/family-hub-tablet/" + path for path in pages if path != "today"}


def test_report_excludes_user_links():
    data = empty_household()
    data["members"] = [{"id": "one", "name": "Member", "ha_user_id": "private"}]
    result = chore_report(data, date(2027, 1, 1))
    assert len(result["preview"]) == 28
    assert "private" not in str(result)
    assert "settings" not in result

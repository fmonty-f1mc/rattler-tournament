import anvil.server
import anvil.users
from anvil.tables import app_tables
import pytest


@pytest.fixture
def tournament_entries():
    user = app_tables.users.add_row(email="committee@example.com", enabled=True)
    anvil.users.force_login(user)
    tournament = app_tables.tournaments.add_row(year=2026, course="Test Course")
    golfer = app_tables.golfers.add_row(name="Guest")
    player = app_tables.golfers.add_row(name="Player")
    non_player_entry = app_tables.tournament_entries.add_row(
        tournament=tournament, golfer=golfer, is_player=False, amount_paid=30, handicap=12,
    )
    legacy_player_entry = app_tables.tournament_entries.add_row(
        tournament=tournament, golfer=player,
    )
    category = app_tables.budget_categories.add_row(tournament=tournament, name="Lodging", total=30)
    share = app_tables.budget_shares.add_row(
        entry=non_player_entry, category=category, paid=True, paid_amount=30,
    )
    foursome = app_tables.tournament_foursomes.add_row(
        tournament=tournament, sequence=1, player_1=legacy_player_entry, tee_time="8:30 AM",
    )
    try:
        yield tournament, non_player_entry, legacy_player_entry, share, foursome
    finally:
        anvil.users.logout()
        for table in (
            app_tables.tournament_foursomes, app_tables.budget_shares,
            app_tables.budget_categories, app_tables.tournament_entries,
            app_tables.golfers, app_tables.tournaments, app_tables.users,
        ):
            table.delete_all_rows()


def test_make_player_keeps_expenses_payments_and_tee_times(tournament_entries):
    tournament, entry, _, share, foursome = tournament_entries
    result = anvil.server.call("make_tournament_entry_player", tournament, entry)
    assert result["ok"]
    assert result["tee_time_groups_added"] == 1

    entries = anvil.server.call("list_tournament_entries", tournament)
    converted = next(row for row in entries if row.get_id() == entry.get_id())
    assert len(entries) == 2
    assert converted["is_player"] is True
    assert converted["amount_paid"] == 30
    assert converted["handicap"] == 12
    assert share["entry"] == converted
    assert share["paid"] is True
    assert share["paid_amount"] == 30
    original_group, added_group = anvil.server.call("list_tournament_foursomes", tournament)
    assert original_group == foursome
    assert original_group["tee_time"] == "8:30 AM"
    assert added_group["sequence"] == 2
    assert added_group["player_1"] == converted
    assert added_group["tee_time"] == ""
    assert anvil.server.call("save_tournament_entry_details_batch", tournament, [
        {"entry": converted, "division": "", "handicap": 14},
    ])["ok"]


def test_remove_non_player_keeps_roster_and_tee_times(tournament_entries):
    tournament, entry, player, share, foursome = tournament_entries
    golfer = entry["golfer"]
    entry_id = entry.get_id()
    share_id = share.get_id()
    assert anvil.server.call("remove_tournament_entry", tournament, entry, True)["ok"]

    assert app_tables.tournament_entries.get_by_id(entry_id) is None
    assert app_tables.budget_shares.get_by_id(share_id) is None
    assert app_tables.golfers.has_row(golfer)
    assert anvil.server.call("list_tournament_entries", tournament) == [player]
    assert anvil.server.call("list_tournament_foursomes", tournament) == [foursome]


def test_non_player_actions_reject_wrong_tournament_and_player_entries(tournament_entries):
    tournament, entry, legacy_player, _, _ = tournament_entries
    other_tournament = app_tables.tournaments.add_row(year=2025, course="Other Course")

    assert not anvil.server.call("make_tournament_entry_player", other_tournament, entry)["ok"]
    assert not anvil.server.call("remove_tournament_entry", other_tournament, entry, True)["ok"]
    assert not anvil.server.call("make_tournament_entry_player", tournament, legacy_player)["ok"]
    assert not anvil.server.call("remove_tournament_entry", tournament, legacy_player, True)["ok"]
    assert anvil.server.call("make_tournament_entry_player", tournament, entry)["ok"]
    assert not anvil.server.call("make_tournament_entry_player", tournament, entry)["ok"]
    assert not anvil.server.call("remove_tournament_entry", tournament, entry, True)["ok"]
    assert len(anvil.server.call("list_tournament_entries", tournament)) == 2


def test_player_removal_opens_exact_slot_and_preserves_other_tee_times(tournament_entries):
    tournament, _, player, _, group = tournament_entries
    remaining_player = app_tables.tournament_entries.add_row(
        tournament=tournament, golfer=app_tables.golfers.add_row(name="Remaining player"), is_player=True,
    )
    group.update(group_label="Early tee time", player_3=remaining_player)
    later_player = app_tables.tournament_entries.add_row(
        tournament=tournament, golfer=app_tables.golfers.add_row(name="Later player"), is_player=True,
    )
    later_group = app_tables.tournament_foursomes.add_row(
        tournament=tournament, sequence=2, tee_time="8:40 AM", player_1=later_player,
    )

    assert anvil.server.call("remove_tournament_entry", tournament, player)["ok"]
    groups = anvil.server.call("list_tournament_foursomes", tournament)
    assert groups == [group, later_group]
    assert groups[0]["player_1"] is None
    assert groups[0]["player_3"] == remaining_player
    assert groups[0]["group_label"] == "Early tee time"
    assert groups[0]["tee_time"] == "8:30 AM"
    assert groups[1]["player_1"] == later_player
    assert groups[1]["tee_time"] == "8:40 AM"

    assert anvil.server.call("save_tournament_foursomes", tournament, [
        {"entries": [None, None, remaining_player, None], "group_label": "Early tee time", "tee_time": "8:30 AM"},
        {"entries": [later_player, None, None, None], "tee_time": "8:40 AM"},
    ])["ok"]
    saved_group, _ = anvil.server.call("list_tournament_foursomes", tournament)
    assert saved_group["player_1"] is None
    assert saved_group["player_3"] == remaining_player


def test_last_player_removal_keeps_empty_tee_time_editable(tournament_entries):
    tournament, _, player, _, group = tournament_entries
    assert anvil.server.call("remove_tournament_entry", tournament, player)["ok"]
    groups = anvil.server.call("list_tournament_foursomes", tournament)
    assert groups == [group]
    assert groups[0]["tee_time"] == "8:30 AM"
    assert all(groups[0][f"player_{slot}"] is None for slot in range(1, 5))

    assert anvil.server.call("save_tournament_foursomes", tournament, [
        {"entries": [None] * 4, "tee_time": "8:35 AM"},
    ])["ok"]
    updated_group, = anvil.server.call("list_tournament_foursomes", tournament)
    assert updated_group == group
    assert updated_group["tee_time"] == "8:35 AM"


def test_roster_delete_opens_slots_across_tournaments(tournament_entries):
    tournament, _, player, _, group = tournament_entries
    golfer = player["golfer"]
    other_tournament = app_tables.tournaments.add_row(year=2025, course="Other Course")
    other_entry = app_tables.tournament_entries.add_row(tournament=other_tournament, golfer=golfer)
    other_group = app_tables.tournament_foursomes.add_row(
        tournament=other_tournament, sequence=1, tee_time="9:15 AM", player_4=other_entry,
    )

    assert anvil.server.call("delete_golfer", golfer)["ok"]
    first_group, = anvil.server.call("list_tournament_foursomes", tournament)
    second_group, = anvil.server.call("list_tournament_foursomes", other_tournament)
    assert first_group == group
    assert first_group["player_1"] is None
    assert first_group["tee_time"] == "8:30 AM"
    assert second_group == other_group
    assert second_group["player_4"] is None
    assert second_group["tee_time"] == "9:15 AM"


def test_bulk_add_appends_groups_and_continues_saved_interval(tournament_entries):
    tournament, _, player, _, first_group = tournament_entries
    first_group.update(tee_time="11:50 a.m.", group_label="Original group")
    second_player = app_tables.tournament_entries.add_row(
        tournament=tournament, golfer=app_tables.golfers.add_row(name="Second player"), is_player=True,
    )
    second_group = app_tables.tournament_foursomes.add_row(
        tournament=tournament, sequence=2, tee_time="12:00 PM", player_1=second_player,
    )
    new_golfers = [app_tables.golfers.add_row(name=f"New player {index}") for index in range(5)]
    candidates = [player["golfer"], *new_golfers, new_golfers[0]]
    result = anvil.server.call("add_golfers_to_tournament", tournament, candidates)
    assert result["ok"]
    assert result["added_count"] == 5
    assert result["already_entered_count"] == 1
    assert result["tee_time_groups_added"] == 2
    assert not anvil.server.call("add_golfers_to_tournament", tournament, candidates)["ok"]

    groups = anvil.server.call("list_tournament_foursomes", tournament)
    assert groups[:2] == [first_group, second_group]
    assert groups[0]["group_label"] == "Original group"
    assert [group["player_1"] for group in groups[:2]] == [player, second_player]
    assert [group["tee_time"] for group in groups] == ["11:50 a.m.", "12:00 PM", "12:10 PM", "12:20 PM"]
    assert [group["sequence"] for group in groups] == [1, 2, 3, 4]
    appended_players = [
        group[f"player_{slot}"]
        for group in groups[2:]
        for slot in range(1, 5)
        if group[f"player_{slot}"] is not None
    ]
    assert sorted(entry["golfer"].get_id() for entry in appended_players) == sorted(
        golfer.get_id() for golfer in new_golfers
    )

    stale_save = anvil.server.call("save_tournament_foursomes", tournament, [
        {"entries": [player], "tee_time": "11:50 a.m."},
        {"entries": [second_player], "tee_time": "12:00 PM"},
    ])
    assert not stale_save["ok"]
    assert anvil.server.call("list_tournament_foursomes", tournament) == groups


def test_single_add_keeps_sheet_and_leaves_time_blank_for_irregular_schedule(tournament_entries):
    tournament, _, _, _, first_group = tournament_entries
    for sequence, tee_time in [(2, "8:40 AM"), (3, "8:55 AM")]:
        existing_entry = app_tables.tournament_entries.add_row(
            tournament=tournament, golfer=app_tables.golfers.add_row(name=f"Player {sequence}"), is_player=True,
        )
        app_tables.tournament_foursomes.add_row(
            tournament=tournament, sequence=sequence, player_1=existing_entry, tee_time=tee_time,
        )

    golfer = app_tables.golfers.add_row(name="New player")
    result = anvil.server.call("add_golfer_to_tournament", tournament, golfer)
    assert result["ok"]
    assert result["tee_time_groups_added"] == 1
    groups = anvil.server.call("list_tournament_foursomes", tournament)
    assert groups[0] == first_group
    assert [group["tee_time"] for group in groups] == ["8:30 AM", "8:40 AM", "8:55 AM", ""]
    assert groups[-1]["player_1"] == result["entry"]


def test_add_without_sheet_and_add_as_non_player_do_not_create_groups(tournament_entries):
    tournament, _, _, _, first_group = tournament_entries
    guest = app_tables.golfers.add_row(name="New guest")
    result = anvil.server.call("add_golfers_to_tournament", tournament, [guest], False)
    assert result["ok"]
    assert result["tee_time_groups_added"] == 0
    assert anvil.server.call("list_tournament_foursomes", tournament) == [first_group]

    first_group.delete()
    golfer = app_tables.golfers.add_row(name="New player")
    result = anvil.server.call("add_golfers_to_tournament", tournament, [golfer])
    assert result["ok"]
    assert result["tee_time_groups_added"] == 0
    assert anvil.server.call("list_tournament_foursomes", tournament) == []

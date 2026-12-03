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
    assert anvil.server.call("make_tournament_entry_player", tournament, entry)["ok"]

    entries = anvil.server.call("list_tournament_entries", tournament)
    converted = next(row for row in entries if row.get_id() == entry.get_id())
    assert len(entries) == 2
    assert converted["is_player"] is True
    assert converted["amount_paid"] == 30
    assert converted["handicap"] == 12
    assert share["entry"] == converted
    assert share["paid"] is True
    assert share["paid_amount"] == 30
    assert anvil.server.call("list_tournament_foursomes", tournament) == [foursome]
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


def test_existing_player_removal_still_clears_tee_times(tournament_entries):
    tournament, entry, player, _, _ = tournament_entries
    assert anvil.server.call("remove_tournament_entry", tournament, player)["ok"]
    assert anvil.server.call("list_tournament_entries", tournament) == [entry]
    assert anvil.server.call("list_tournament_foursomes", tournament) == []

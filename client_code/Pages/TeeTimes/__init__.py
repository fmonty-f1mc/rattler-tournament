from ._anvil_designer import TeeTimesTemplate
from anvil import *
import anvil.js
import anvil.server
from anvil.js.window import window
from ...Components.Scoring.FoursomeRow import FoursomeRow


class TeeTimes(TeeTimesTemplate):
  def initialize(self, app):
    self.app = app
    self.group_order_picker.items = [
      ("Frontload (smaller groups first)", "frontload"),
      ("Backload (smaller groups last)", "backload"),
    ]
    self.clear()

  def clear(self):
    self._player_options = {}
    self.tee_time_count.text = ""
    self.first_tee_time.text = ""
    self.tee_time_interval.text = ""
    self.group_order_picker.selected_value = "backload"
    self.foursome_group_rows.items = []
    self.tee_times_status.text = "Create or select a tournament first."

  def load(self, tournament, player_entries):
    foursomes = anvil.server.call("list_tournament_foursomes", tournament)
    self._player_options = {}
    for entry in player_entries:
      name = entry["golfer"]["name"]
      division = (entry["division"] or "").strip()
      label = f"{name} - {division}" if division else name
      self._player_options[entry.get_id()] = (label, entry)
    items = []
    for group in foursomes:
      players = [group[f"player_{slot}"] for slot in range(1, 5)]
      items.append(self._group_item(
        group["sequence"],
        group["group_label"] or f"Group {group['sequence']}",
        [player for player in players if player is not None],
        group["tee_time"] or "",
      ))
    self._set_group_items(items)
    default_count = len(items) or (len(player_entries) + 3) // 4
    self.tee_time_count.text = str(default_count) if default_count else ""
    if foursomes:
      self.tee_times_status.text = "Tee time groups are saved."
    elif player_entries:
      self.tee_times_status.text = "Generate tee time groups or add a group to get started."
    else:
      self.tee_times_status.text = "Add players under Tournament entries to create tee time groups."

  @staticmethod
  def _group_item(sequence, label, entries, tee_time=""):
    return {
      "sequence": sequence,
      "group_label": label,
      "tee_time": tee_time,
      **{
        f"player_{slot}": entries[slot - 1] if slot <= len(entries) else None
        for slot in range(1, 5)
      },
    }

  def _set_group_items(self, items):
    self.foursome_group_rows.items = items
    self._refresh_player_options()

  def _refresh_player_options(self):
    assigned_ids = set()
    for group in self.foursome_group_rows.items or []:
      for slot in range(1, 5):
        entry = group[f"player_{slot}"]
        if entry is not None:
          assigned_ids.add(entry.get_id())
    unassigned = [
      option for entry_id, option in self._player_options.items()
      if entry_id not in assigned_ids
    ]
    for row in self.foursome_group_rows.get_components():
      assert isinstance(row, FoursomeRow)
      row.update_player_options(unassigned, self._player_options)

  @handle("generate_foursomes_button", "click")
  def generate_foursomes_click(self, **event_args):
    if self.app.current_event is None:
      self.tee_times_status.text = "Create or select a tournament first."
      return
    self._set_busy(True)
    try:
      result = anvil.server.call(
        "build_tournament_foursomes",
        self.app.current_event,
        self.tee_time_count.text or "",
        self.group_order_picker.selected_value,
      )
    finally:
      self._set_busy(False)
    if not result["ok"]:
      self.tee_times_status.text = result["message"]
      return

    existing_groups = {
      group["sequence"]: group
      for group in self.foursome_group_rows.items or []
    }
    group_items = []
    for grouping in result["groupings"]:
      existing = existing_groups.get(grouping["sequence"], {})
      group_items.append(self._group_item(
        grouping["sequence"],
        existing.get("group_label") or grouping["group_label"],
        grouping["entries"],
        existing.get("tee_time") or "",
      ))
    self._set_group_items(group_items)
    self.tee_times_status.text = (
      f"Generated {result['group_count']} groups. Review the players and tee times, then choose Save tee time groups."
    )

  @handle("assign_tee_times_button", "click")
  def assign_tee_times_click(self, **event_args):
    if self.app.current_event is None:
      self.tee_times_status.text = "Create or select a tournament first."
      return
    rows = self.foursome_group_rows.get_components()
    if not rows:
      self.tee_times_status.text = "Add or generate groups before assigning tee times."
      return
    first_tee_time = (self.first_tee_time.text or "").strip()
    interval = (self.tee_time_interval.text or "").strip()
    if not first_tee_time or not interval:
      self.tee_times_status.text = "Enter both a first tee time and an interval."
      return

    self._set_busy(True)
    try:
      result = anvil.server.call("schedule_tee_times", first_tee_time, interval, len(rows))
    finally:
      self._set_busy(False)
    if not result["ok"]:
      self.tee_times_status.text = result["message"]
      return

    for row, tee_time in zip(rows, result["tee_times"]):
      assert isinstance(row, FoursomeRow)
      row.set_tee_time(tee_time)
    self.tee_times_status.text = "Tee times assigned. Choose Save tee time groups to keep them."

  @handle("add_foursome_group_button", "click")
  def add_foursome_group_click(self, **event_args):
    if self.app.current_event is None:
      self.tee_times_status.text = "Create or select a tournament first."
      return
    if not self.app._player_entries:
      self.tee_times_status.text = "Add players to this tournament before adding groups."
      return

    groups = list(self.foursome_group_rows.items or [])
    sequence = len(groups) + 1
    groups.append(self._group_item(sequence, f"Group {sequence}", []))
    self._set_group_items(groups)
    self.tee_times_status.text = "Group added. Assign 1–4 players to each group before saving."

  @handle("foursome_group_rows", "x-players-changed")
  def players_changed(self, **event_args):
    self._refresh_player_options()
    self.tee_times_status.text = "Group edits are unsaved."

  @handle("foursome_group_rows", "x-grouping-changed")
  def grouping_changed(self, **event_args):
    self.tee_times_status.text = "Group edits are unsaved."

  def _set_busy(self, busy):
    controls = (
      self.tee_time_count, self.group_order_picker,
      self.first_tee_time, self.tee_time_interval,
      self.generate_foursomes_button, self.assign_tee_times_button, self.add_foursome_group_button,
      self.save_foursomes_button, self.print_tee_times_button, self.app.event_picker,
    ) + self.app._navigation_buttons()
    for control in controls:
      control.enabled = not busy
    for row in self.foursome_group_rows.get_components():
      assert isinstance(row, FoursomeRow)
      row.set_enabled(not busy)

  @handle("print_tee_times_button", "click")
  def print_tee_times_click(self, **event_args):
    rows = self.foursome_group_rows.get_components()
    if not rows:
      self.tee_times_status.text = "Generate tee time groups or add a group before printing."
      return

    groups = []
    for sequence, row in enumerate(rows, 1):
      assert isinstance(row, FoursomeRow)
      assignment = row.get_assignment()
      label = assignment["group_label"] or f"Group {sequence}"
      tee_time = assignment["tee_time"] or "Time TBD"
      names = [entry["golfer"]["name"] for entry in assignment["entries"]]
      groups.append({
        "heading": f"{tee_time} · {label}",
        "players": ", ".join(names) or "No players assigned",
      })
    self.print_tournament_label.text = self.app.selected_tournament_name.text
    self.print_group_rows.items = groups

    body = window.document.body
    assert body is not None
    body_classes = body.classList
    window.addEventListener(
      "afterprint",
      anvil.js.report_exceptions(lambda event: body_classes.remove("printing-tee-times")),
      {"once": True},
    )
    body_classes.add("printing-tee-times")
    window.print()

  @handle("save_foursomes_button", "click")
  def save_foursomes_click(self, **event_args):
    if self.app.current_event is None:
      self.tee_times_status.text = "Create or select a tournament first."
      return
    rows = self.foursome_group_rows.get_components()
    if not rows:
      self.tee_times_status.text = "Generate tee time groups or add a group before saving."
      return

    assignments = []
    for row in rows:
      assert isinstance(row, FoursomeRow)
      assignments.append(row.get_assignment())
    self._set_busy(True)
    try:
      result = anvil.server.call("save_tournament_foursomes", self.app.current_event, assignments)
    finally:
      self._set_busy(False)
    if not result["ok"]:
      self.tee_times_status.text = result["message"]
      return

    self.app._loaded_event_views.discard("round_one")
    self._set_group_items([
      self._group_item(
        sequence,
        assignment["group_label"] or f"Group {sequence}",
        assignment["entries"],
        assignment["tee_time"],
      )
      for sequence, assignment in enumerate(assignments, 1)
    ])
    self.tee_times_status.text = "Tee time groups saved. Go to Round One to enter scores."

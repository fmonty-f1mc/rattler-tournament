from ._anvil_designer import RoundOneTemplate
from anvil import *
import anvil.server
import re
from ...Components.Scoring.RoundOneScoreGroup import RoundOneScoreGroup


class RoundOne(RoundOneTemplate):
  def initialize(self, app):
    self.app = app
    self.clear()

  def clear(self):
    self._score_drafts = {}
    self._groups = []
    self.group_picker.items = []
    self._show_group(0)
    self.round_one_status.text = "Create or select a tournament first."
    self.round_one_status.visible = True

  def load(self, tournament):
    groups = anvil.server.call("list_tournament_foursomes", tournament)
    items = []
    for group in groups:
      entries = [group[f"player_{slot}"] for slot in range(1, 5)]
      items.append({
        "group_label": group["group_label"] or f"Group {group['sequence']}",
        "tee_time": group["tee_time"] or "",
        "scores": [self._score_item(entry) for entry in entries if entry is not None],
        "status": (
          "Score edits are unsaved."
          if any(entry is not None and entry.get_id() in self._score_drafts for entry in entries)
          else ""
        ),
      })
    self._groups = sorted(items, key=lambda item: self._tee_time_sort_key(item["tee_time"]))
    group_options = []
    for index, group in enumerate(self._groups):
      label = group["group_label"]
      tee_time = group["tee_time"].strip()
      if tee_time:
        label = f"{label} ({tee_time})"
      group_options.append((label, index))
    self.group_picker.items = group_options
    self._show_group(0)
    self.round_one_status.text = "Save groups under Create tee times to start entering scores."
    self.round_one_status.visible = not items

  @staticmethod
  def _tee_time_sort_key(tee_time):
    # Missing or unrecognized times sort after the day's scheduled groups.
    end_of_day = 24 * 60
    text = tee_time.strip().lower().replace(".", "")
    match = re.match(r"^([0-9]{1,2})(?::([0-9]{2}))?\s*(am|pm)?$", text)
    if match is None:
      return end_of_day
    hours, minutes, period = match.groups()
    hours = int(hours)
    minutes = int(minutes or "0")
    if hours >= 24 or minutes >= 60:
      return end_of_day
    if period:
      if not 1 <= hours <= 12:
        return end_of_day
      hours = hours % 12 + (12 if period == "pm" else 0)
    return hours * 60 + minutes

  def _show_group(self, index):
    count = len(self._groups)
    self._group_index = max(0, min(index, count - 1))
    self.score_groups.items = self._groups[self._group_index:self._group_index + 1]
    self.group_picker.visible = count > 0
    self.group_picker.selected_value = self._group_index if count else None
    self.group_position.text = f"Page {self._group_index + 1} of {count}" if count else ""
    self.group_position.visible = count > 1
    self.previous_group_button.visible = count > 1
    self.next_group_button.visible = count > 1
    self._update_group_navigation()

  def _update_group_navigation(self, saving=False):
    self.group_picker.enabled = not saving and len(self._groups) > 1
    self.previous_group_button.enabled = not saving and self._group_index > 0
    self.next_group_button.enabled = not saving and self._group_index + 1 < len(self._groups)

  @handle("group_picker", "change")
  def group_picker_change(self, **event_args):
    index = self.group_picker.selected_value
    if index is not None and index != self._group_index:
      self._show_group(index)

  @handle("previous_group_button", "click")
  def previous_group_click(self, **event_args):
    self._show_group(self._group_index - 1)

  @handle("next_group_button", "click")
  def next_group_click(self, **event_args):
    self._show_group(self._group_index + 1)

  def _score_item(self, entry):
    saved_score = entry["gross_18"]
    saved_text = str(saved_score) if saved_score is not None and saved_score > 0 else ""
    return {
      "entry": entry,
      "gross_18": self._score_drafts.get(entry.get_id(), saved_text),
    }

  @handle("score_groups", "x-score-changed")
  def score_changed(self, entry, gross, **event_args):
    self._score_drafts[entry.get_id()] = gross

  def _set_saving(self, saving):
    self._update_group_navigation(saving)
    controls = (self.app.event_picker,) + self.app._navigation_buttons()
    for control in controls:
      control.enabled = not saving
    for row in self.score_groups.get_components():
      assert isinstance(row, RoundOneScoreGroup)
      row.set_enabled(not saving)

  @handle("score_groups", "x-save-scores")
  def save_scores(self, group: RoundOneScoreGroup, scores, **event_args):
    self._set_saving(True)
    try:
      result = anvil.server.call("save_round_one_scores_batch", self.app.current_event, scores)
    finally:
      self._set_saving(False)
    if not result["ok"]:
      group.set_status(result["message"])
      return

    for score in scores:
      self._score_drafts.pop(score["entry"].get_id(), None)
    count = result["saved_count"]
    player_word = "player" if count == 1 else "players"
    group.set_status(f"Scores saved for {count} {player_word}.")

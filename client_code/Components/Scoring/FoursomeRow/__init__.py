from ._anvil_designer import FoursomeRowTemplate
from anvil import *


class FoursomeRow(FoursomeRowTemplate):
  def __init__(self, **properties):
    super().__init__(**properties)
    self._player_pickers = (self.player_1, self.player_2, self.player_3, self.player_4)

  def update_player_options(self, unassigned, player_options):
    for slot, picker in enumerate(self._player_pickers, 1):
      entry = self.item[f"player_{slot}"]
      if entry is None:
        options = unassigned
      else:
        option = player_options.get(entry.get_id())
        if option is None:
          option = (entry["golfer"]["name"], entry)
        options = [option]
      picker.items = [("Open slot", None)] + options
      picker.selected_value = entry

  def get_assignment(self):
    return {
      "group_label": (self.group_name_box.text or "").strip(),
      "tee_time": (self.tee_time_box.text or "").strip(),
      "entries": [
        picker.selected_value
        for picker in self._player_pickers
        if picker.selected_value is not None
      ],
    }

  def set_tee_time(self, tee_time):
    self.item["tee_time"] = tee_time
    self.tee_time_box.text = tee_time

  def set_enabled(self, enabled):
    for control in (self.group_name_box, self.tee_time_box) + self._player_pickers:
      control.enabled = enabled

  @handle("group_name_box", "change")
  @handle("tee_time_box", "change")
  def grouping_changed(self, **event_args):
    self.item["group_label"] = (self.group_name_box.text or "").strip()
    self.item["tee_time"] = (self.tee_time_box.text or "").strip()
    self.parent.raise_event("x-grouping-changed")

  @handle("player_1", "change")
  @handle("player_2", "change")
  @handle("player_3", "change")
  @handle("player_4", "change")
  def players_changed(self, **event_args):
    for slot, picker in enumerate(self._player_pickers, 1):
      self.item[f"player_{slot}"] = picker.selected_value
    self.parent.raise_event("x-players-changed")

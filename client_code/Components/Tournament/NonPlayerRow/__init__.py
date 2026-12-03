from ._anvil_designer import NonPlayerRowTemplate
from anvil import handle


class NonPlayerRow(NonPlayerRowTemplate):
  @handle("make_player_button", "click")
  def make_player_click(self, **event_args):
    self._raise_action(make_player=True)

  @handle("remove_button", "click")
  def remove_click(self, **event_args):
    self._raise_action(make_player=False)

  def _raise_action(self, make_player):
    self.make_player_button.enabled = False
    self.remove_button.enabled = False
    try:
      self.parent.raise_event("x-non-player-action", entry=self.item, make_player=make_player)
    finally:
      self.make_player_button.enabled = True
      self.remove_button.enabled = True

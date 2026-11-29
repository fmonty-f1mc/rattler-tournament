from ._anvil_designer import ScoreRowTemplate
from anvil import *


class ScoreRow(ScoreRowTemplate):
  @handle("gross_box", "change")
  def gross_box_change(self, **event_args):
    self.item["gross_18"] = self.gross_box.text
    self.parent.raise_event(
      "x-score-changed",
      entry=self.item["entry"],
      gross=self.gross_box.text,
    )

from ._anvil_designer import RoundOneScoreGroupTemplate
from anvil import *
from ..ScoreRow import ScoreRow


class RoundOneScoreGroup(RoundOneScoreGroupTemplate):
  def __init__(self, **properties):
    super().__init__(**properties)

  def set_enabled(self, enabled):
    self.save_scores_button.enabled = enabled
    for row in self.score_rows.get_components():
      assert isinstance(row, ScoreRow)
      row.gross_box.enabled = enabled

  def set_status(self, text):
    self.item["status"] = text
    self.group_status.text = text

  @handle("score_rows", "x-score-changed")
  def score_changed(self, entry, gross, **event_args):
    self.set_status("Score edits are unsaved.")
    self.parent.raise_event("x-score-changed", entry=entry, gross=gross)

  @handle("save_scores_button", "click")
  def save_scores_click(self, **event_args):
    scores = []
    for row in self.score_rows.get_components():
      assert isinstance(row, ScoreRow)
      gross = (row.gross_box.text or "").strip()
      if gross:
        scores.append({"entry": row.item["entry"], "gross": gross})
    if not scores:
      self.set_status("Enter at least one gross score before saving.")
      return
    self.parent.raise_event("x-save-scores", group=self, scores=scores)

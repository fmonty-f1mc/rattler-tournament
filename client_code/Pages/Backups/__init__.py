from ._anvil_designer import BackupsTemplate
from anvil import *
import anvil.media
import anvil.server


class Backups(BackupsTemplate):
  def __init__(self, **properties):
    super().__init__(**properties)

  def initialize(self, app):
    self.app = app
    self._busy = False

  def _set_busy(self, busy):
    self._busy = busy
    self.download_button.enabled = not busy
    self.backup_file.enabled = not busy
    self.import_button.enabled = not busy and self.backup_file.file is not None
    self.replacement_file.enabled = not busy
    self.replace_button.enabled = not busy and self.replacement_file.file is not None

  @handle("backup_file", "change")
  def backup_file_change(self, **event_args):
    self.import_button.enabled = not self._busy and self.backup_file.file is not None
    self.import_status.text = ""

  @handle("replacement_file", "change")
  def replacement_file_change(self, **event_args):
    self.replace_button.enabled = not self._busy and self.replacement_file.file is not None
    self.replace_status.text = ""

  @handle("download_button", "click")
  def download_button_click(self, **event_args):
    self._set_busy(True)
    self.download_button.text = "Preparing backup…"
    try:
      anvil.media.download(anvil.server.call("download_app_backup"))
    finally:
      self.download_button.text = "Download backup"
      self._set_busy(False)

  @handle("import_button", "click")
  def import_button_click(self, **event_args):
    file = self.backup_file.file
    if file is None:
      return

    if self._restore("import_app_backup", file, self.import_button, self.import_status):
      self.backup_file.clear()
      self.import_button.enabled = False
      self.app._load_players()
      self.app._load_events()

  @handle("replace_button", "click")
  def replace_button_click(self, **event_args):
    file = self.replacement_file.file
    if file is None or not confirm(
      f'Replace every current tournament record across all years with the records in "{file.name}"? '
      "This also discards any unsaved edits in the dashboard.",
      title="Replace all tournament data?",
      buttons=[("Cancel", False), ("Replace all tournament data", True)],
    ):
      return

    if self._restore("replace_app_backup", file, self.replace_button, self.replace_status):
      alert(self.replace_status.text, title="Replacement complete")
      self.app._reload_after_delete()

  def _restore(self, callable_name, file, button, status):
    original_text = button.text
    self._set_busy(True)
    button.text = "Restoring backup…"
    status.text = ""
    try:
      result = anvil.server.call(callable_name, file)
      if not result["ok"]:
        status.text = result["message"]
        return False

      status.text = f"Restored {result['count']} records."
      return True
    finally:
      button.text = original_text
      self._set_busy(False)

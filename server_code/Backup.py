import json
from math import isfinite
from datetime import date, datetime, timezone

import anvil.server
import anvil.users
from anvil import BlobMedia, Media
from anvil.tables import Row, app_tables, in_transaction


# Restore parent tables before the tables that link to them.
_BACKUP_TABLES = (
  "awards",
  "golfers",
  "tournaments",
  "budget_categories",
  "tournament_entries",
  "budget_shares",
  "historical_imports",
  "news_posts",
  "rattler_pairings",
  "round_two_pairings",
  "tournament_awards",
  "tournament_divisions",
  "tournament_foursomes",
)

_LINK_TARGETS = {
  "budget_categories": {"tournament": "tournaments"},
  "budget_shares": {"entry": "tournament_entries", "category": "budget_categories"},
  "historical_imports": {"tournament": "tournaments"},
  "news_posts": {"tournament": "tournaments"},
  "rattler_pairings": {
    "tournament": "tournaments",
    "first_entry": "tournament_entries",
    "second_entry": "tournament_entries",
  },
  "round_two_pairings": {
    "tournament": "tournaments",
    "first_entry": "tournament_entries",
    "second_entry": "tournament_entries",
  },
  "tournament_awards": {"tournament": "tournaments", "award": "awards", "golfer": "golfers"},
  "tournament_divisions": {"tournament": "tournaments"},
  "tournament_entries": {"tournament": "tournaments", "golfer": "golfers"},
  "tournament_foursomes": {
    "tournament": "tournaments",
    "player_1": "tournament_entries",
    "player_2": "tournament_entries",
    "player_3": "tournament_entries",
    "player_4": "tournament_entries",
  },
}


class _InvalidBackup(ValueError):
  pass


def _may_download(user: Row | None) -> bool:
  return (
    user is not None
    and user["enabled"] is True
    and user["can_download_backup"] is True
  )


@anvil.server.callable
def can_download_backup() -> bool:
  return _may_download(anvil.users.get_user())


def _backup_value(value, column_type):
  if value is None:
    return None
  if column_type == "link_single":
    return value.get_id()
  if isinstance(value, date):
    return value.isoformat()
  return value


@in_transaction
def _read_backup_tables():
  tables = {}
  for name in _BACKUP_TABLES:
    table = app_tables[name]
    columns = _column_types(table)
    tables[name] = {
      "columns": columns,
      "rows": [
        {
          "id": row.get_id(),
          "values": {
            column: _backup_value(row[column], column_type)
            for column, column_type in columns.items()
          },
        }
        for row in table.search()
      ],
    }
  return tables


def _column_types(table):
  return {column["name"]: column["type"] for column in table.list_columns()}


@anvil.server.callable(require_user=_may_download)
def download_app_backup() -> BlobMedia:
  exported_at = datetime.now(timezone.utc)
  backup = {
    "format_version": 1,
    "exported_at": exported_at.isoformat(),
    "tables": _read_backup_tables(),
  }
  content = json.dumps(backup, ensure_ascii=False, indent=2).encode("utf-8")
  return BlobMedia(
    "application/json",
    content,
    name=f"rattler-backup-{exported_at:%Y%m%dT%H%M%SZ}.json",
  )


def _restore_value(value, column_type):
  if value is None or column_type == "simpleObject":
    return value
  if column_type == "string" and isinstance(value, str):
    return value
  if column_type == "bool" and type(value) is bool:
    return value
  if column_type == "number" and type(value) in (int, float):
    try:
      if isfinite(value):
        return value
    except OverflowError:
      pass
  if column_type in ("date", "datetime") and isinstance(value, str):
    try:
      return (date if column_type == "date" else datetime).fromisoformat(value)
    except ValueError:
      pass
  raise _InvalidBackup(f"Expected a {column_type} value.")


def _parse_backup(file: Media | None):
  if not isinstance(file, Media):
    raise _InvalidBackup("Choose a JSON backup file.")
  try:
    backup = json.loads(file.get_bytes())
  except (ValueError, RecursionError) as exc:
    raise _InvalidBackup("The selected file could not be read as JSON.") from exc
  if not isinstance(backup, dict) or type(backup.get("format_version")) is not int or backup["format_version"] != 1:
    raise _InvalidBackup("Choose a version 1 backup downloaded from this app.")
  tables = backup.get("tables")
  if not isinstance(tables, dict) or set(tables) != set(_BACKUP_TABLES):
    raise _InvalidBackup("The backup must contain all 13 tournament data tables.")

  parsed = {}
  for name in _BACKUP_TABLES:
    columns = _column_types(app_tables[name])
    records = tables[name]
    if not isinstance(records, dict) or records.get("columns") != columns:
      raise _InvalidBackup(f"The columns for {name} do not match this app.")
    if not isinstance(records.get("rows"), list):
      raise _InvalidBackup(f"The backup has an invalid row list for {name}.")

    rows = parsed[name] = {}
    targets = _LINK_TARGETS.get(name, {})
    for index, record in enumerate(records["rows"], 1):
      if not isinstance(record, dict):
        raise _InvalidBackup(f"Invalid record in {name}, row {index}.")
      row_id, values = record.get("id"), record.get("values")
      if not isinstance(row_id, str) or not row_id or row_id in rows:
        raise _InvalidBackup(f"Invalid or duplicate ID in {name}, row {index}.")
      if not isinstance(values, dict) or set(values) != set(columns):
        raise _InvalidBackup(f"Invalid columns in {name}, row {index}.")

      row = rows[row_id] = {}
      for column, column_type in columns.items():
        value = values[column]
        try:
          if column_type == "link_single" and value is not None:
            if not isinstance(value, str) or value not in parsed[targets[column]]:
              raise _InvalidBackup("The linked record is missing.")
            row[column] = value
          else:
            row[column] = _restore_value(value, column_type)
        except _InvalidBackup as exc:
          raise _InvalidBackup(f"{name}, row {index}, {column}: {exc}") from exc
  return parsed


@in_transaction
def _restore_backup_tables(parsed, replace_existing: bool) -> int | None:
  if replace_existing:
    for name in reversed(_BACKUP_TABLES):
      for row in app_tables[name].search():
        row.delete()
  elif any(len(app_tables[name].search()) for name in _BACKUP_TABLES):
    return None

  restored = {}
  count = 0
  for name, records in parsed.items():
    targets = _LINK_TARGETS.get(name, {})
    values_to_insert = [
      {
        column: restored[targets[column]][value] if column in targets and value is not None else value
        for column, value in values.items()
      }
      for values in records.values()
    ]
    rows = app_tables[name].add_rows(values_to_insert) if values_to_insert else []
    restored[name] = dict(zip(records, rows, strict=True))
    count += len(rows)
  return count


@anvil.server.callable(require_user=_may_download)
def import_app_backup(file: Media | None) -> dict[str, bool | int | str]:
  return _import_backup(file, replace_existing=False)


@anvil.server.callable(require_user=_may_download)
def replace_app_backup(file: Media | None) -> dict[str, bool | int | str]:
  return _import_backup(file, replace_existing=True)


def _import_backup(file: Media | None, *, replace_existing: bool) -> dict[str, bool | int | str]:
  try:
    parsed = _parse_backup(file)
  except _InvalidBackup as exc:
    return {"ok": False, "message": str(exc)}

  count = _restore_backup_tables(parsed, replace_existing)
  if count is None:
    return {"ok": False, "message": "Import requires all tournament data tables to be empty."}
  return {"ok": True, "count": count}

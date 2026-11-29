import json
from datetime import date, datetime, timezone

import anvil.server
import anvil.users
from anvil import BlobMedia
from anvil.tables import Row, app_tables, in_transaction


# These tables contain the tournament app's records. Authentication is managed by Users.
_BACKUP_TABLES = (
  "awards",
  "budget_categories",
  "budget_shares",
  "golfers",
  "historical_imports",
  "news_posts",
  "rattler_pairings",
  "round_two_pairings",
  "tournament_awards",
  "tournament_divisions",
  "tournament_entries",
  "tournament_foursomes",
  "tournaments",
)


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
    columns = {column["name"]: column["type"] for column in table.list_columns()}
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

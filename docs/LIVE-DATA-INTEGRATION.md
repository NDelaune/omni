# Scheduled inventory feeds (local export connectors)

This adds an automatic **reference-file refresh**, not automatic stock corrections. Omni's administrator approves a single local source and store. The scheduler checks for an upstream snapshot, imports it as an owned reference file, and records the latest successfully read version. The owner still chooses **Inventory → Choose store → Select the file → Preview → Confirm**. Scheduled feeds never assume that an omitted SKU is zero.

## Three supported profiles

- `aws-quick-csv`: one UTF-8 CSV file exported by AWS Quick/QuickSight or an approved upstream exporter into a local folder. The exporter must normalize the fields. Omni does **not** log into AWS or call its API.
- `pos-csv`: one UTF-8 CSV inventory snapshot produced by a POS system, not a transaction stream. No vendor-specific POS API or credentials are included.
- `sqlite-view`: a separate, local, consistently published SQLite database with a pre-approved view. Omni opens it read-only and queries the named view only. Use a checkpointed rollback-journal snapshot with no WAL/SHM/journal sidecars. It is not a live PostgreSQL connector; the separate [read-only SQL refresh runner](SQL-REFRESH.md) remains available for approved views. PostgreSQL and cloud/POS live integrations still need credentials, infrastructure, actual source formats and acceptance testing.

## One-time administrator setup

1. Create/provision the right store and owner in Omni. Keep the numeric store ID from the inventory store list; confirm the upstream system uses the intended store code.
2. Put a profile **outside the repository** in a protected local folder (restrict permissions to trusted admins and the schedule service account). The source path is fixed, relative to this folder; no parent traversal, linked locations, or network paths. Give the producer only the access needed to deliver its exports. For CSV, publish the completed file with atomic rename; for SQLite, publish a consistent standalone snapshot rather than attaching Omni to an actively written WAL database.
3. Declare the exact ordered column names (lowercase identifiers). Every row must have `sku`, `quantity`, `as_of`, and `store_code`. Optional `name` and `reorder_at` columns may be included and mapped in Inventory; any other declared fields remain reference-only. Each SKU must be nonblank and unique for this store; quantities must be whole, nonnegative counts; leading-zero identifiers must already be text. Every row needs the **same actual data snapshot time** in UTC as `YYYY-MM-DDTHH:MM:SSZ`. Do not use arrival/refresh time as the measurement time. Reject stale or future snapshots, duplicate keys, wrong store codes, changed columns and empty files.

Example profile `north-quick.json` (all names are fictional; replace IDs, account, folder and timestamps with approved values for your deployment):

```json
{
  "kind": "aws-quick-csv",
  "company": "Practice company",
  "owner": "owner",
  "snapshot": "north-quick.csv",
  "store_id": 1,
  "store_code": "N01",
  "source": "drop/north-quick.csv",
  "columns": ["sku", "quantity", "as_of", "store_code"],
  "max_age_minutes": 60
}
```

Example CSV with fictional counts; replace the illustrative timestamp with the actual UTC time of the upstream count before testing:

```csv
sku,quantity,as_of,store_code
00037,8,2026-12-23T05:00:00Z,N01
00042,3,2026-12-23T05:00:00Z,N01
```

For POS use a separate profile with `"kind": "pos-csv"`, `"source": "drop/north-pos.csv"`, and `"snapshot": "north-pos.csv"`; use the same required columns and timestamp semantics.

For an approved SQLite export use a separate profile with `"kind": "sqlite-view"`, `"source": "drop/north.sqlite3"`, `"snapshot": "north-sql.csv"`, and add `"view": "approved_inventory"`. The existing database must contain that named **view**, not a table. In upstream SQLite, identifiers, store code and snapshot timestamps must be stored as TEXT (an integer SKU has already lost leading zeros); the producer can export a view equivalent to:

```sql
CREATE VIEW approved_inventory AS
SELECT sku, quantity, as_of, store_code FROM approved_inventory_export;
```

Only administrators of the separately approved upstream database should configure the view. Omni does not execute this DDL. The input must contain 1–5,000 rows and fit 5 MiB extracted size, within existing parser limits. Use least-privilege local filesystem permissions. Changing a profile's source, columns or freshness settings requires a distinct snapshot name, avoiding accidental remapping of an existing catalog entry.

## Run one check

From the Omni checkout with its normal Python environment:

```text
python scripts/approved_feed_runner.py --manifest "C:\Practice\feeds\north-quick.json" --db "C:\Practice\omni.sqlite3" --state "C:\Practice\feeds\schedule.sqlite3" --interval-minutes 5
```

The target Omni DB must exist with the approved owner and store. The scheduling state file is separate from the target and source. Choose 5–1,440 minutes and no more than the profile's freshness window. The program checks once and exits; it never starts a background service on its own. A lock prevents overlaps using this same scheduler-state DB. Keep one state database per scheduled deployment and schedule the command under a dedicated least-privilege account. The JSON result is redacted; it contains only status and Unix UTC timing fields, not credentials, paths or product records. **refreshed**, **unchanged**, **not_due**, **busy**, and **failed** distinguish the result. `last_success` refers to the latest successful read (including unchanged fresh data); `as_of` reflects the upstream measurement. Run monitoring on schedule and alert on failed/missing refreshes; if a scheduler stops entirely, the Inventory UI still rejects a feed after its freshness window.

Windows Task Scheduler: create a task, specify the existing trusted Python executable as Program/script, put the absolute path to `scripts\approved_feed_runner.py` and the approved flags above in Arguments, and pick a repeat interval of five minutes. Set Start in to the Omni checkout and **Do not start a new instance** if already running. Select an appropriate least-privilege account, without adding passwords to flags. The user's machine must be on or configured by its administrator to run at the required times.

Linux cron example (replace fictional paths and Python executable with yours):

```cron
*/5 * * * * /opt/omni/.venv/bin/python /opt/omni/scripts/approved_feed_runner.py --manifest /srv/feeds/north-quick.json --db /srv/omni/workspace.sqlite3 --state /srv/feeds/schedule.sqlite3 --interval-minutes 5
```

These are instructions, not an installed or enabled scheduled job.

## Operator workflow and failure boundaries

In My files, new snapshots have collection **Scheduled inventory feeds**, tag **approved-feed**, and tag for the connector type. AWS Quick and SQLite get their corresponding catalog origin, POS uses File. The reference snapshot includes exact source bytes (SQLite is represented as generated CSV), upstream timestamp, store binding and version. Before posting counts, select the approved Omni store, UTC date matching the upstream as_of, and original SKU/quantity columns; the server rechecks these at Preview and Confirm. A later reference revision does not update saved stock automatically. Older previews cannot be committed after the source changes, a stale file expires, or a read fails. Existing confirmed counts remain historical facts; omissions are never replaced with zero. Source names already in use by another profile or manually imported file cannot be overwritten by this runner. Conversely, a manual import cannot replace a scheduled feed under the same name or remove its store/freshness binding. A new snapshot with an earlier upstream timestamp or conflicting bytes at the same timestamp is rejected. A duplicate unchanged, still-fresh snapshot is idempotent.

Missing or malformed, stale, wrong-store, unauthorized and duplicate-key feeds fail without replacing the old active version. For a matching previously imported profile, failures mark the old source as needing a refresh, while preserving history and last-success state. The profile/source identity is fingerprinted without storing source paths in the workspace. Protected directories and profile approval, trusted producer, source backups, OS access controls, endpoint security and clock synchronization remain deployment obligations. A local scheduling connector cannot establish the authenticity or completeness of an upstream export without the approved producer.

Run the controlled synthetic regressions:

```text
python -m unittest discover -s tests -p test_approved_feed_runner.py -v
```

These cover the real CLI and WSGI inventory preview/confirm paths, local CSV exports for AWS Quick and POS, SQLite approved view reads, source bytes unchanged, leading zeros, catalog metadata, version history, schedule deferral, missing/stale/duplicate/conflicting export preservation, wrong-store/column/date and expired/revoked checks, and nonzero omitted records retaining previous counts. No AWS/POS account, actual business data, hosted environment, real-time vendor integration, or installed scheduler was tested.

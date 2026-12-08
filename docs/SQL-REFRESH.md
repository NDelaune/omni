# Schedule an approved SQL snapshot

The runner does **one due check and exits**. It uses Omni’s existing [read-only SQL snapshot manifests](../README.md#approved-sql-snapshots). Configure only views the database owner has approved for reporting. SQLite opens the source read-only; PostgreSQL requires a least-privilege read-only account, an approved view, and an administrator-configured libpq service. Use credentials outside the manifest; do not commit manifests, workspace databases, keys, or scheduler logs.

## Prepare and verify once

1. Provision the manifest's Omni company and owner. Use a distinct snapshot filename for each approved source; don't reuse a name after repointing its manifest to a different system. Use an absolute manifest path when creating a scheduler action. A relative SQLite source path in the manifest is resolved next to the manifest.
2. Create a restricted directory for scheduler state and logs. Use **one separate state database per Omni workspace**, shared by all its refresh jobs. Do not put the state inside the source or workspace databases. Use local protected storage, not a network share.
3. In the same Python environment used by Omni, run:
   ```sh
   python scripts/sql_refresh_runner.py --manifest /srv/omni-private/approved.json --db /srv/omni-private/workspace.sqlite3 --state /srv/omni-private/refresh-state.sqlite3 --interval-minutes 60
   ```
   On Windows replace the paths with your own absolute Windows paths. Check that the SQL snapshot appeared in Omni’s import catalog, verify sampled values against the approved view, and rerun to confirm the result is `not_due`. PostgreSQL must be qualified against the actual approved service separately; the synthetic tests use SQLite.

## Trigger the due check

- **Windows Task Scheduler:** Create a task for the restricted Omni service account. Choose a trigger that repeats every five minutes; set the action to **Start a program**, with the Omni virtual environment’s `python.exe` as the program. Enter the absolute runner path followed by the arguments above, quoting every path that contains spaces. Set **Start in** to the Omni app directory. In Settings, set **If the task is already running** to **Do not start a new instance**; a reasonable execution limit protects against a network call that stops responding. Test using **Run** before enabling the trigger.
- **Linux cron:** An example for a restricted service account (change all paths):
  ```cron
  */5 * * * * /opt/omni/.venv/bin/python /opt/omni/scripts/sql_refresh_runner.py --manifest /srv/omni-private/approved.json --db /srv/omni-private/workspace.sqlite3 --state /srv/omni-private/refresh-state.sqlite3 --interval-minutes 60 >> /srv/omni-private/refresh.log 2>&1
  ```
  Restrict and rotate the output log. The five-minute trigger checks whether the requested 60-minute interval is due; it does not query the view every five minutes. The allowed interval is 5–1,440 minutes.

## Read the result

- `refreshed`: a new snapshot version is active. `unchanged`: the approved read succeeded but the data and mapping did not change.
- `not_due`: no query was sent; `busy`: another runner holding the shared schedule-state lock was not interrupted. A past-due job executes once, not once per missed interval.
- `failed`: no new version is activated when the query or publication fails. The prior version stays available and, if it is still the active version and can be updated, its card in the catalog shows that refresh failed. The runner exits 1 and logs a redacted status without record values, credentials, or raw connection errors. Check the account, manifest and database locally before retrying. Failed attempts also follow the configured interval.
- Timestamps in the JSON status are Unix seconds. The last successful timestamp tracks a successful read even if an unchanged snapshot did not acquire a new version. The runner does not automatically apply a source snapshot as a store count or write to the source database.

Pause the OS task before withdrawing a view or changing a service account. Neither this code nor its tests install a schedule or verify an actual production connection.

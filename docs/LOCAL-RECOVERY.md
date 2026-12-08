# Back up and restore a local Omni workspace

Use the same Omni version for the backup and the restore drill. The examples
below use `python`; on Windows, `py -3` also works. Run the commands from the
Omni directory and replace the example paths with paths on your device.

1. Create a protected destination folder on a local filesystem that supports
   hard links (for example NTFS, APFS or ext4). Restrict it to authorized
   operators. On Windows, set the folder's access permissions before copying;
   the script does not manage Windows ACLs.
2. Back up the active database (the default is `~/.omni/workspace.sqlite3`):
   ```text
   python scripts/workspace_backup.py backup "<workspace.sqlite3>" "<private folder>/omni-backup.sqlite3"
   ```
   SQLite copies committed changes consistently, including changes still in
   the write-ahead log. Don't manually copy the active database file. A busy
   database can time out; pause imports and retry to a new path.
3. Restore the backup to a **new** path on a trusted machine:
   ```text
   python scripts/workspace_backup.py restore "<private folder>/omni-backup.sqlite3" "<private folder>/restore-drill.sqlite3"
   python app.py --db "<private folder>/restore-drill.sqlite3" --port 8758
   ```
4. Compare the restored report, close scope, source versions and audit history
   against the baseline. If exercising grants, use a separate approved test
   environment. Opening in local mode issues a new local owner key; keep
   existing keys unchanged only when using `--serve-only` and an authorized
   key already works. Keep the original database until acceptance. For a local
   rollback, stop the test instance and relaunch the original workspace;
   don't overwrite it.

The tool checks for the expected workspace structure, SQLite integrity, foreign
keys and active revision references. It refuses an existing destination or
journal sidecar. It does not migrate an older schema, recover a damaged file,
encrypt contents, rotate credentials, manage retention, or validate a shared
deployment. Use only trusted backups. A restored copy includes original import
files, historical revisions, accounts, credential hashes, grants, and audit
records. Treat backups and restore drills as sensitive as live data: keep them
in controlled encrypted storage, never in Git, and assign a retention and
deletion owner. On POSIX, the new file has mode 0600; on Windows, it relies on
the destination folder's ACL.

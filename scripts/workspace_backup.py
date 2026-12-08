"""Copy and check a trusted Omni workspace without overwriting another database."""

import argparse
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import time


# Structural compatibility check for the current Omni workspace.
REQUIRED_COLUMNS = {
    "accounts": "tenant user token",
    "sources": "id tenant owner name head warning",
    "revisions": "source version refreshed config tables original",
    "grants": "source user accepted",
    "rules": "tenant user supplier alias sku proof confirmed",
    "views": "tenant user name criteria",
    "close_scopes": "tenant user scope",
    "audit": "tenant user action source at",
    "snapshots": "id tenant user saved report",
    "snapshot_inputs": "snapshot source",
}


def check_workspace(db):
    db.execute("PRAGMA trusted_schema=OFF")
    schema = dict(db.execute("SELECT name, type FROM sqlite_schema"))
    if schema.get("forget_snapshots") != "trigger":
        raise ValueError("Database does not have the expected Omni workspace schema.")
    for name, columns in REQUIRED_COLUMNS.items():
        if schema.get(name) != "table":
            raise ValueError("Database does not have the expected Omni workspace schema.")
        actual = {row[1] for row in db.execute(f"PRAGMA table_info({name})")}
        if not set(columns.split()).issubset(actual):
            raise ValueError("Database does not have the expected Omni workspace schema.")
    if db.execute("PRAGMA integrity_check(1)").fetchall() != [("ok",)]:
        raise ValueError("Database failed the SQLite integrity check.")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Database has a broken foreign-key reference.")
    if db.execute(
        """SELECT 1 FROM sources s LEFT JOIN revisions r
        ON r.source=s.id AND r.version=s.head WHERE r.source IS NULL LIMIT 1"""
    ).fetchone() is not None:
        raise ValueError("A workspace source is missing its active revision.")


def require_vacant(path):
    for suffix in ("", "-wal", "-shm", "-journal"):
        if os.path.lexists(str(path) + suffix):
            raise FileExistsError("Destination or a SQLite sidecar already exists.")


def copy_workspace(source, destination):
    """Publish a consistent standalone snapshot to a new path only."""
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Source must be a regular SQLite workspace file.")
    destination = Path(destination)
    destination = destination.parent.resolve(strict=True) / destination.name
    require_vacant(destination)

    with tempfile.TemporaryDirectory(prefix=".omni-copy-", dir=destination.parent) as tmp:
        staging = Path(tmp) / "snapshot.sqlite3"
        fd = os.open(staging, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=15)) as src,
            closing(sqlite3.connect(staging, timeout=15)) as dst,
        ):
            src.execute("PRAGMA trusted_schema=OFF")
            # A consistent SQLite snapshot includes committed data still in the WAL.
            deadline = time.monotonic() + 30

            def progress(_status, _remaining, _total):
                if time.monotonic() > deadline:
                    raise TimeoutError("SQLite backup did not finish in time.")

            src.backup(dst, pages=128, progress=progress, sleep=0.1)
            check_workspace(dst)
            # Make the copied database self-contained before publishing the file.
            if dst.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise ValueError("Could not create a standalone SQLite copy.")
        with staging.open("r+b") as f:
            os.fsync(f.fileno())
        require_vacant(destination)
        # Same-filesystem hard link publishes atomically and never replaces a file
        # created by another process between the earlier check and publication.
        os.link(staging, destination)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    for operation, help_text in (
        ("backup", "Copy a workspace to a protected new backup path."),
        ("restore", "Copy a trusted backup to a new workspace path."),
    ):
        command = commands.add_parser(operation, help=help_text)
        command.add_argument("source", type=Path)
        command.add_argument("destination", type=Path)
    args = parser.parse_args(argv)
    try:
        copy_workspace(args.source, args.destination)
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"Omni {args.operation} failed: {exc}\n")
    print(f"Verified Omni {args.operation} created. No existing workspace was replaced.")


if __name__ == "__main__":
    main()

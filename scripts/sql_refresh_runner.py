"""Run one due check for an operator-approved Omni SQL snapshot."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app
import sql_snapshot
import store

MAX_FILE = 64 * 1024
MIN_INTERVAL = 5
MAX_INTERVAL = 24 * 60
SCHEMA = """CREATE TABLE IF NOT EXISTS refresh_jobs(
  job TEXT PRIMARY KEY, last_attempt INTEGER NOT NULL,
  last_success INTEGER, status TEXT NOT NULL)"""


def inputs(manifest, db):
    db = db.resolve(strict=True)
    manifest = manifest.resolve(strict=True)
    with manifest.open("rb") as f:
        raw = f.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError("Manifest exceeds the size limit.")
    m = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(m, dict):
        raise ValueError("Expected a manifest object.")
    who = m["company"], m["owner"]
    if any(not isinstance(v, str) or not 1 <= len(v.strip()) <= 100 for v in who):
        raise ValueError("Use a provisioned company and owner.")
    name = app.safe_name(m["snapshot"])
    if not name.endswith(".csv") or m["driver"] not in {"sqlite", "postgresql"}:
        raise ValueError("Use an approved SQLite or PostgreSQL view and a CSV snapshot name.")
    for label in ("view", "key"):
        sql_snapshot.ident(m[label])
    if m["driver"] == "sqlite":
        # Resolve relative source paths relative to the approved manifest, not the scheduler's cwd.
        m["database"] = str((manifest.parent / m["database"]).resolve())
        source = Path(m["database"])
        if source == db or (source.exists() and source.samefile(db)):
            raise ValueError("The source database and Omni workspace must be separate.")
    return db, m, who, name


def previous_sql(db, m, who, name):
    previous = store.head(db, who, name)
    if previous:
        row = db.execute(
            "SELECT config FROM revisions WHERE source=? AND version=?",
            (previous["id"], previous["head"]),
        ).fetchone()
        cfg = json.loads(row["config"])
        if (cfg.get("connector"), cfg.get("view"), cfg.get("key")) != (
            m["driver"], m["view"], m["key"]
        ):
            raise ValueError("The snapshot name is already used by a different import.")
    return previous


def mark_failed(db_path, m, who, name, old_head):
    with contextlib.closing(store.connect(db_path)) as db, db:
        previous = previous_sql(db, m, who, name)
        if old_head and previous and previous["head"] == old_head:
            db.execute(
                "UPDATE sources SET warning=? WHERE id=? AND head=?",
                ("SQL read failed at " + store.now(), previous["id"], old_head),
            )


def worker(db_path, m, who, name):
    with contextlib.closing(store.connect(db_path)) as db, db:
        if not db.execute("SELECT 1 FROM accounts WHERE tenant=? AND user=?", who).fetchone():
            raise ValueError("Provision the approved owner first.")
        old = previous_sql(db, m, who, name)
        old_head = old["head"] if old else None
        data, tables = sql_snapshot.read_view(m)
        cfg = app.defaults(tables[0], m["role"])
        cfg.update(coverage=m.get("coverage", ""), complete=m.get("complete") is True,
                   connector=m["driver"], view=m["view"], key=m["key"])
        if "receipt_scope" in m:
            cfg["receipt_scope"] = m["receipt_scope"]
        if "columns" in m:
            headers = tables[0]["rows"][0]["values"]
            cfg["columns"] = {f: headers.index(col) for f, col in m["columns"].items()}
        db.execute("BEGIN IMMEDIATE")
        current = previous_sql(db, m, who, name)
        if (current["head"] if current else None) != old_head:
            raise ValueError("The source changed during refresh.")
        version = store.publish(db, who, name, data, tables, cfg, old_head)
        return "unchanged" if version == old_head else "refreshed"


def run_due(manifest, db_path, state_path, interval, clock=time.time):
    db_path, m, who, name = inputs(manifest, db_path)
    if not MIN_INTERVAL <= interval <= MAX_INTERVAL:
        raise ValueError("Interval must be from 5 to 1440 minutes.")
    state_path = state_path.resolve()
    protected = [db_path, manifest.resolve()]
    if m["driver"] == "sqlite":
        protected.append(Path(m["database"]))
    if any(state_path == p or (state_path.exists() and p.exists() and state_path.samefile(p))
           for p in protected):
        raise ValueError("Use a separate scheduling state database.")
    identity = json.dumps([str(db_path), *who, name], separators=(",", ":"))
    job = hashlib.sha256(identity.encode()).hexdigest()
    # A database write lock, held through the refresh, coordinates callers and releases on process exit.
    with contextlib.closing(sqlite3.connect(state_path, timeout=0)) as lock, lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY:
                return {"status": "busy"}
            raise
        lock.execute(SCHEMA)
        previous = lock.execute(
            "SELECT last_attempt,last_success FROM refresh_jobs WHERE job=?", (job,)
        ).fetchone()
        now = int(clock())
        if previous and now < previous[0] + interval * 60:
            return {"status": "not_due", "last_success": previous[1],
                    "next_due": previous[0] + interval * 60}
        with contextlib.closing(store.connect(db_path)) as target:
            old = previous_sql(target, m, who, name)
        try:
            status = worker(db_path, m, who, name)
        except Exception:
            # This boundary converts source errors to a redacted scheduler status.
            # The worker context rolls back any uncommitted workspace changes first.
            status = "failed"
        last_success = previous[1] if previous else None
        if status == "failed":
            try:
                mark_failed(db_path, m, who, name, old["head"] if old else None)
            except (sqlite3.Error, OSError, ValueError):
                pass
        else:
            last_success = int(clock())
        lock.execute(
            """INSERT INTO refresh_jobs VALUES(?,?,?,?)
               ON CONFLICT(job) DO UPDATE SET last_attempt=excluded.last_attempt,
               last_success=excluded.last_success,status=excluded.status""",
            (job, now, last_success, status),
        )
    return {"status": status, "last_attempt": now, "last_success": last_success,
            "next_due": now + interval * 60}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--state", type=Path, help="Separate protected SQLite schedule-state file.")
    parser.add_argument("--interval-minutes", type=int, default=60)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.state is None:
            parser.error("--state is required")
        result = run_due(args.manifest, args.db, args.state, args.interval_minutes)
        print(json.dumps(result, sort_keys=True))
        return int(result["status"] == "failed")
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, ImportError):
        # No driver messages, connection details or dataset values are emitted to a scheduler log.
        print(json.dumps({"status": "failed", "reason": "Check the approved manifest and workspace."}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

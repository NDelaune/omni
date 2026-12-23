"""One due check for a fixed, administrator-approved inventory feed.

This adapter only publishes versioned reference snapshots. Inventory is saved
by the owner in the normal preview/confirm workflow, never by a scheduler.
"""
import argparse
import contextlib
import csv
from datetime import UTC, datetime, timedelta
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app
import inventory
import sql_snapshot
import store
from extract import MAX_GENERATED_FILE as MAX_FILE, MAX_COLS, MAX_CELLS, table

MAX_MANIFEST = 64 * 1024
MAX_ROWS = 5000
KINDS = {"aws-quick-csv": "aws-quick", "pos-csv": "file", "sqlite-view": "sql"}
SCHEMA = """CREATE TABLE IF NOT EXISTS approved_feed_jobs(
 job TEXT PRIMARY KEY,last_attempt INTEGER NOT NULL,last_success INTEGER,
 status TEXT NOT NULL)"""
FIELDS = {"kind", "company", "owner", "snapshot", "store_id", "store_code",
          "source", "columns", "max_age_minutes"}
REQUIRED_COLUMNS = {"sku", "quantity", "as_of", "store_code"}


def checked_path(path, parent):
    # Fixed path below the approved manifest directory, not a URL, glob, or device.
    if not isinstance(path, str) or not path or len(path) > 300:
        raise ValueError("Invalid approved source path.")
    p = Path(path)
    if p.is_absolute() or p.drive or any(x in ("..", ".") for x in p.parts):
        raise ValueError("Use a fixed relative source path in the approved directory.")
    if any(not re.fullmatch(r"[A-Za-z0-9_. -]{1,100}", x) or x.endswith((".", " "))
           or getattr(os.path, "isreserved", lambda _: False)(x)
           for x in p.parts):
        raise ValueError("Unsupported source path component.")
    target = parent / p
    # This also rejects a pre-existing symlink/reparse junction anywhere below parent.
    current = parent
    for part in p.parts:
        current /= part
        if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
            raise ValueError("Do not use linked source paths.")
    if target.resolve() != target or not target.is_relative_to(parent):
        raise ValueError("Source must remain in its approved directory.")
    return target


def same_path(a, b):
    return a == b or (a.exists() and b.exists() and a.samefile(b))


def protect(paths):
    return [q for p in paths for q in [p, *(Path(str(p) + s) for s in
                                          ("-wal", "-shm", "-journal"))]]


def inputs(manifest, db, state):
    if any(str(x.absolute()).startswith("\\\\") for x in (manifest, db, state)):
        raise ValueError("Use local files, not network paths.")
    manifest, db = manifest.resolve(strict=True), db.resolve(strict=True)
    if any(str(x).startswith("\\\\") for x in (manifest, db)):
        raise ValueError("Use local files, not network paths.")
    with manifest.open("rb") as f:
        raw = f.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Manifest is too large.")
    m = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object)
    if not isinstance(m, dict) or m.get("kind") not in KINDS:
        raise ValueError("Select an approved feed type.")
    required = FIELDS | ({"view"} if m["kind"] == "sqlite-view" else set())
    if set(m) != required:
        raise ValueError("Manifest fields differ from the approved format.")
    who = (m["company"], m["owner"])
    for value in (*who, m["store_code"]):
        if not isinstance(value, str) or not 1 <= len(value) <= 100 or value != value.strip() or not value.isprintable():
            raise ValueError("Company, owner and store code must be printable text.")
    sid = inventory.as_id(m["store_id"])
    name = app.safe_name(m["snapshot"])
    if not name.lower().endswith(".csv"):
        raise ValueError("Use a distinct CSV snapshot name.")
    columns = m["columns"]
    if (not isinstance(columns, list) or not 4 <= len(columns) <= MAX_COLS or
        any(not isinstance(x, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", x) for x in columns)
        or len(set(columns)) != len(columns) or not REQUIRED_COLUMNS <= set(columns)):
        raise ValueError("Declare exact source columns including sku, quantity, as_of, store_code.")
    age = m["max_age_minutes"]
    if type(age) is not int or not 5 <= age <= 1440:
        raise ValueError("Use a freshness interval between 5 and 1440 minutes.")
    source = checked_path(m["source"], manifest.parent)
    if m["kind"] == "sqlite-view":
        sql_snapshot.ident(m["view"])
        if source.suffix.lower() not in {".sqlite", ".sqlite3", ".db"}:
            raise ValueError("Use a separately approved SQLite database.")
    elif source.suffix.lower() != ".csv":
        raise ValueError("Use a CSV export.")
    if any(same_path(source, p) for p in protect([db, manifest])):
        raise ValueError("Feed and Omni workspace must be separate.")
    state = state.resolve()
    if str(state).startswith("\\\\"):
        raise ValueError("Use a local scheduling state file.")
    if state.suffix.lower() not in {".sqlite", ".sqlite3", ".db"}:
        raise ValueError("Use a separate SQLite scheduling state file.")
    if any(same_path(state, p) for p in protect([db, manifest, source])):
        raise ValueError("Use a separate scheduling state file.")
    # Never publish a local path; store an opaque profile fingerprint instead.
    identity = json.dumps([m, str(source)], sort_keys=True, separators=(",", ":")).encode()
    m["fingerprint"] = hashlib.sha256(identity).hexdigest()
    return m, db, state, source, who, name, sid


def unique_object(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("Duplicate manifest field.")
        result[k] = v
    return result


def check_active_owner(db, who, sid):
    inventory.owned_store(db, who, sid)
    row = db.execute("""SELECT a.user FROM accounts a
        LEFT JOIN account_key_state k ON a.tenant=k.tenant AND a.user=k.user
        WHERE a.tenant=? AND a.user=? AND k.revoked_at IS NULL
        AND (k.expires_at IS NULL OR k.expires_at>?)""", (*who, store.now())).fetchone()
    if row is None:
        raise PermissionError("Active feed owner account required.")


def stamp(value):
    # Exact UTC only ensures order and comparison are not ambiguous. No timestamp inference.
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        raise ValueError("Every row needs the exact UTC snapshot timestamp.")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def read_csv(source):
    # The producer should publish via atomic rename; a read during mutation is rejected.
    before = source.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_FILE:
        raise ValueError("Invalid or oversized export.")
    with source.open("rb") as f:
        opened = os.fstat(f.fileno())
        raw = f.read(MAX_FILE + 1)
        after = os.fstat(f.fileno())
    def identity(s):
        return s.st_ino, s.st_dev, s.st_size, s.st_mtime_ns
    if (len(raw) > MAX_FILE or identity(before) != identity(opened)
            or identity(opened) != identity(after) or identity(after) != identity(source.stat())):
        raise ValueError("The source changed during refresh.")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    return raw, rows


def read_sql(source, view):
    # Source is a concrete local SQLite database, never an arbitrary query or a write.
    if not stat.S_ISREG(source.stat().st_mode):
        raise ValueError("Source must be a regular database file.")
    # WAL-mode SQLite files can require sidecar writes even with a read-only
    # connection. Require a separately published rollback-mode snapshot instead.
    with source.open("rb") as f:
        header = f.read(20)
    if (header[:16] != b"SQLite format 3\x00" or header[18:20] != b"\x01\x01"
            or any(Path(str(source)+x).exists() for x in ("-wal","-shm","-journal"))):
        raise ValueError("Publish a checkpointed rollback-journal SQLite snapshot without sidecars.")
    view_sql = sql_snapshot.ident(view)
    deadline = time.monotonic() + 10
    with contextlib.closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_FILE)
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name=? AND type='view'", (view,)).fetchone():
            raise ValueError("Select an approved read-only view.")
        cursor = db.execute(f'SELECT * FROM {view_sql} ORDER BY "sku" LIMIT {MAX_ROWS + 1}')
        columns = [x[0] for x in cursor.description]
        if not REQUIRED_COLUMNS <= set(columns) or len(columns) > MAX_COLS:
            raise ValueError("Approved view is missing required fields.")
        sku, as_of, code = (columns.index(x) for x in ("sku", "as_of", "store_code"))
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(columns)
        records = [columns]
        for row in cursor:
            if len(records) > MAX_ROWS or time.monotonic() > deadline:
                raise ValueError("View is too large.")
            if any(not isinstance(row[i], str) for i in (sku, as_of, code)):
                raise ValueError("SKU, store code, and timestamps must be declared as text.")
            if any(x is not None and not isinstance(x, (str, int, float)) for x in row):
                raise ValueError("View contains an unsupported field type.")
            values = ["" if x is None else str(x) for x in row]
            if any(len(v) > 32000 for v in values):
                raise ValueError("A view field exceeds the limit.")
            writer.writerow(values)
            if output.tell() > MAX_FILE:
                raise ValueError("View is too large.")
            records.append(values)
        raw = output.getvalue().encode("utf-8")
        if len(raw) > MAX_FILE:
            raise ValueError("View is too large.")
        return raw, iter(records)


def snapshot(m, source, now):
    # Recheck the fixed resolved path at the read boundary.
    if source.is_symlink() or getattr(source, "is_junction", lambda: False)() or source.resolve(strict=True) != source:
        raise ValueError("Source path changed.")
    if m["kind"] == "sqlite-view":
        raw, rows = read_sql(source, m["view"])
    else:
        raw, rows = read_csv(source)
    headers = next(rows, None)
    if headers != m["columns"]:
        raise ValueError("Source columns changed.")
    indexes = {h: i for i, h in enumerate(headers)}
    entries = [("Header", headers, {}, "")]
    as_of = None
    seen = set()
    for n, row in enumerate(rows, 2):
        if n > MAX_ROWS + 1 or len(row) != len(headers) or n * len(headers) > MAX_CELLS:
            raise ValueError("Feed has an invalid or oversized row set.")
        if any(len(v) > 32000 or not v.isprintable() and v != "" for v in row):
            raise ValueError("Feed contains an invalid field.")
        key = row[indexes["sku"]]
        if (not key or len(key) > 120 or key != key.strip() or key in seen
                or row[indexes["store_code"]] != m["store_code"]):
            raise ValueError("Duplicate/invalid SKU or wrong store code.")
        seen.add(key)
        inventory.whole_count(row[indexes["quantity"]])
        moment = stamp(row[indexes["as_of"]])
        if as_of is None:
            as_of = moment
        elif moment != as_of:
            raise ValueError("Mixed upstream snapshot timestamps.")
        entries.append((f"Row {n}", row, {}, ""))
    if as_of is None:
        raise ValueError("No snapshot rows; zero stock is not inferred.")
    current = datetime.fromtimestamp(now, UTC)
    if as_of > current or current - as_of > timedelta(minutes=m["max_age_minutes"]):
        raise ValueError("Upstream snapshot is stale or future-dated.")
    t = table("Approved inventory feed", entries)
    if len(t["rows"]) != len(entries) or any(r["excluded"] for r in t["rows"]):
        raise ValueError("Feed contains excluded or ambiguous rows.")
    return raw, [t], as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), indexes


def previous_snapshot(db, who, name, m):
    old = store.head(db, who, name)
    if old:
        rev = db.execute("SELECT config FROM revisions WHERE source=? AND version=?", (old["id"], old["head"])).fetchone()
        cfg = json.loads(rev["config"])
        if cfg.get("approved_feed", {}).get("fingerprint") != m["fingerprint"]:
            raise ValueError("Snapshot name belongs to a different profile.")
        return old, cfg
    return None, None


def worker(db_path, m, source, who, name, sid, now):
    with contextlib.closing(store.connect(db_path)) as db:
        check_active_owner(db, who, sid)
        old, _ = previous_snapshot(db, who, name, m)
        old_version = old["head"] if old else None
        data, tables, as_of, indexes = snapshot(m, source, now)
        cfg = app.defaults(tables[0], "reference")
        cfg["approved_feed"] = {"fingerprint": m["fingerprint"], "kind": m["kind"],
                               "store_id": sid, "as_of": as_of, "max_age_minutes": m["max_age_minutes"],
                               "sku_col": indexes["sku"], "quantity_col": indexes["quantity"]}
        with db:
            db.execute("BEGIN IMMEDIATE")
            check_active_owner(db, who, sid)
            current, current_cfg = previous_snapshot(db, who, name, m)
            if (current["head"] if current else None) != old_version:
                raise ValueError("Snapshot changed during refresh.")
            proposed = store.digest(data + b"\x00" + json.dumps(cfg, sort_keys=True).encode())
            if current:
                previous_time = current_cfg["approved_feed"]["as_of"]
                if as_of < previous_time or (as_of == previous_time and proposed != old_version):
                    raise ValueError("Older or conflicting upstream snapshot.")
            version = store.publish(db, who, name, data, tables, cfg, old_version)
            if not current:
                store.set_catalog_entry(db, who, store.head(db, who, name)["id"],
                                        {"origin": KINDS[m["kind"]], "collection": "Scheduled inventory feeds",
                                         "tags": ["approved-feed", m["kind"]]})
            return "unchanged" if version == old_version else "refreshed"


def warn(db_path, who, name, m, old_version):
    with contextlib.closing(store.connect(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        old, _ = previous_snapshot(db, who, name, m)
        if old and old["head"] == old_version:
            db.execute("UPDATE sources SET warning=? WHERE id=? AND head=?",
                       ("Approved feed refresh failed; prior snapshot retained.", old["id"], old["head"]))


def run_due(manifest, db_path, state_path, interval, clock=time.time):
    m, db_path, state_path, source, who, name, sid = inputs(manifest, db_path, state_path)
    if type(interval) is not int or not 5 <= interval <= min(m["max_age_minutes"], 1440):
        raise ValueError("Choose 5–1440 minutes, no longer than the freshness window.")
    job = hashlib.sha256(json.dumps([str(db_path), *who, name]).encode()).hexdigest()
    with contextlib.closing(sqlite3.connect(state_path, timeout=0)) as lock, lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY:
                return {"status": "busy"}
            raise
        lock.execute(SCHEMA)
        previous = lock.execute("SELECT last_attempt,last_success FROM approved_feed_jobs WHERE job=?", (job,)).fetchone()
        now = int(clock())
        if previous and now < previous[0] + interval * 60:
            return {"status": "not_due", "last_success": previous[1], "next_due": previous[0] + interval * 60}
        last_success = previous[1] if previous else None
        old_version = None
        try:
            with contextlib.closing(store.connect(db_path)) as target:
                old, _ = previous_snapshot(target, who, name, m)
                old_version = old["head"] if old else None
            status = worker(db_path, m, source, who, name, sid, now)
        except (ValueError, OSError, PermissionError, sqlite3.Error, csv.Error, UnicodeError, KeyError, TypeError):
            status = "failed"
            try:
                warn(db_path, who, name, m, old_version)
            except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
                pass
        else:
            last_success = int(clock())
        lock.execute("""INSERT INTO approved_feed_jobs VALUES(?,?,?,?)
                        ON CONFLICT(job) DO UPDATE SET last_attempt=excluded.last_attempt,
                        last_success=excluded.last_success,status=excluded.status""",
                     (job, now, last_success, status))
    return {"status": status, "last_attempt": now, "last_success": last_success, "next_due": now + interval * 60}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--db", required=True, type=Path)
    p.add_argument("--state", required=True, type=Path)
    p.add_argument("--interval-minutes", type=int, default=5)
    args = p.parse_args()
    os.umask(0o077)
    try:
        result = run_due(args.manifest, args.db, args.state, args.interval_minutes)
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, ImportError):
        result = {"status": "failed", "reason": "Check the approved feed profile and workspace."}
    print(json.dumps(result, sort_keys=True))
    return int(result["status"] == "failed")


if __name__ == "__main__":
    raise SystemExit(main())

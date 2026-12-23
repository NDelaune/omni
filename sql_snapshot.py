"""Import a local administrator-approved view as an owned snapshot.

The manifest is an operator-controlled file, never an HTTP request. Credentials for
PostgreSQL are resolved by libpq using its service and password files.
"""

import argparse
import contextlib
import csv
import io
import json
import re
import sqlite3
import time
from pathlib import Path

import app
import store
from extract import MAX_GENERATED_FILE as MAX_FILE, MAX_ROWS, table


def ident(s):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,62}", s):
        raise ValueError("Manifest identifiers must be simple SQL names.")
    return '"' + s + '"'


def read_view(m):
    view, key = m["view"], m["key"]
    view_sql, key_sql = ident(view), ident(key)
    deadline = time.monotonic() + 10
    if m["driver"] == "sqlite":
        path = Path(m["database"]).resolve(strict=True)
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        is_view = db.execute(
            "SELECT 1 FROM sqlite_schema WHERE name=? AND type='view'", (view,)
        ).fetchone()
        target = view_sql
    elif m["driver"] == "postgresql":
        import psycopg

        schema = m.get("schema", "public")
        target = ident(schema) + "." + view_sql
        db = psycopg.connect(service=m["service"], connect_timeout=5)
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        is_view = db.execute(
            "SELECT 1 FROM information_schema.views WHERE table_schema=%s AND table_name=%s",
            (schema, view),
        ).fetchone()
    else:
        raise ValueError("Choose sqlite or postgresql.")
    with contextlib.closing(db):
        if not is_view:
            raise ValueError("The selected object must be an approved view.")
        cursor = db.execute(
            f"SELECT * FROM {target} ORDER BY {key_sql} LIMIT {MAX_ROWS}"
        )
        headers = [d[0] for d in cursor.description]
        if key not in headers:
            raise ValueError("Key is absent from the view.")
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(headers)
        entries = [("Header", headers, {}, "")]
        seen = set()
        for row in cursor:
            if len(entries) >= MAX_ROWS or time.monotonic() > deadline:
                raise ValueError("Approved view exceeds extraction limits.")
            record = row[headers.index(key)]
            if record is None or str(record) in seen:
                raise ValueError("View key must be unique and non-null.")
            seen.add(str(record))
            values = ["" if v is None else str(v) for v in row]
            writer.writerow(values)
            if output.tell() > MAX_FILE:
                raise ValueError("View exceeds the snapshot size limit.")
            entries.append((f"{view}.{key}={record}", values, {}, ""))
        data = output.getvalue().encode()
        if len(data) > MAX_FILE:
            raise ValueError("View exceeds the snapshot size limit.")
        return data, [table(view, entries)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument(
        "--db", type=Path, default=Path.home() / ".omni" / "workspace.sqlite3"
    )
    args = p.parse_args()
    m = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    who = m["company"], m["owner"]
    name = app.safe_name(m["snapshot"])
    if not name.endswith(".csv"):
        p.error("Use a .csv snapshot filename.")
    with contextlib.closing(store.connect(args.db)) as db, db:
        if not db.execute(
            "SELECT 1 FROM accounts WHERE tenant=? AND user=?", who
        ).fetchone():
            p.error("Provision the owner in this workspace first.")
        previous = store.head(db, who, name)
        try:
            data, tables = read_view(m)
            cfg = app.defaults(tables[0], m["role"])
            cfg.update(
                coverage=m.get("coverage", ""),
                complete=m.get("complete") is True,
                connector=m["driver"],
                view=m["view"],
                key=m["key"],
            )
            if "receipt_scope" in m:
                cfg["receipt_scope"] = m["receipt_scope"]
            if "columns" in m:
                cfg["columns"] = {
                    f: tables[0]["rows"][0]["values"].index(col)
                    for f, col in m["columns"].items()
                }
            db.execute("BEGIN IMMEDIATE")
            version = store.publish(
                db, who, name, data, tables, cfg, previous["head"] if previous else None
            )
        except Exception:
            db.rollback()
            if previous:
                db.execute(
                    "UPDATE sources SET warning=? WHERE id=? AND head=?",
                    ("SQL read failed at " + store.now(), *previous),
                )
                db.commit()
            raise
        print("Published", name, version)


if __name__ == "__main__":
    main()

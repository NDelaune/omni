"""Preview and build bounded, standalone SQLite databases from owned sources."""
import hashlib
import hmac
import json
import math
import re
import secrets
import sqlite3
from contextlib import closing
from decimal import Decimal, InvalidOperation

import store

MAX_TABLES = 8
MAX_COLUMNS = 40
MAX_ROWS = 12000
MAX_CELLS = 160000
MAX_TEXT_BYTES = 12 * 1024 * 1024
MAX_DB_BYTES = 16 * 1024 * 1024
TYPES = {"TEXT", "INTEGER", "REAL"}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}")
INTEGER = re.compile(r"-?(?:0|[1-9][0-9]{0,18})")
REAL = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?")
PREVIEW_KEY = secrets.token_bytes(32)


def ident(name):
    if (not isinstance(name, str) or not NAME.fullmatch(name)
            or name.lower().startswith("sqlite_")):
        raise ValueError("SQL names must be 1–63 ASCII letters, digits or underscores, begin with a letter or underscore, and not start with sqlite_.")
    return '"' + name + '"'


def shape(value, required, optional=()):
    if not isinstance(value, dict) or set(value) - (set(required) | set(optional)) or not set(required) <= set(value):
        raise ValueError("Review the database builder settings.")


def owned_table(db, who, source_id, version):
    if type(source_id) is not int or not 1 <= source_id < 2**63 or not isinstance(version, str):
        raise ValueError("Select an imported dataset.")
    row = db.execute(
        """SELECT s.name,s.head,s.warning,r.config,r.tables
        FROM sources s JOIN revisions r ON r.source=s.id AND r.version=s.head
        WHERE s.id=? AND s.tenant=? AND s.owner=?""", (source_id, *who)
    ).fetchone()
    if not row:
        raise PermissionError()
    if row["head"] != version:
        raise ValueError("A selected source changed. Refresh and preview again.")
    if row["warning"]:
        raise ValueError("A selected source has a pending import warning. Resolve it before exporting.")
    cfg = json.loads(row["config"])
    table = next((t for t in json.loads(row["tables"]) if t["name"] == cfg["table"]), None)
    if not table or table["hidden"] or table["name"] in {"Pages", "Paragraphs"}:
        raise ValueError("Select an imported, visible structured table, not an unstructured document.")
    header = table["rows"][cfg["header"]]
    if header["excluded"] or header["formulas"]:
        raise ValueError("The configured header row contains excluded or formula cells.")
    return row["name"], table["name"], header["values"], table["rows"][cfg["header"] + 1:cfg["end"]]


def safe_default(text, fallback, used=()):
    name = re.sub(r"[^A-Za-z0-9_]", "_", text).strip("_")[:52] or fallback
    if not re.match(r"[A-Za-z_]", name) or name.lower().startswith("sqlite_"):
        name = "data_" + name
    original = name
    n = 2
    while name.lower() in used:
        name = f"{original}_{n}"
        n += 1
    return name


def describe(db, who, body):
    shape(body, {"source_id", "version"})
    name, table, headings, rows = owned_table(db, who, body["source_id"], body["version"])
    used = set()
    columns = []
    for i, heading in enumerate(headings):
        alias = safe_default(heading, f"column_{i+1}", used)
        used.add(alias.lower())
        columns.append({"index": i, "header": heading, "name": alias, "type": "TEXT"})
    return {"source_id": body["source_id"], "version": body["version"], "source": name,
            "table": table, "table_name": safe_default(name.rsplit(".", 1)[0], "dataset"),
            "columns": columns, "candidate_rows": len(rows)}


def convert(value, kind):
    # Blank cells consistently become SQL NULL. Never trim text or coerce codes.
    if value == "":
        return None
    if kind == "TEXT":
        if "\x00" in value:
            raise ValueError("TEXT cells cannot contain NUL characters.")
        return value
    if kind == "INTEGER":
        if not INTEGER.fullmatch(value) or value == "-0":
            raise ValueError("INTEGER needs whole numbers without padding, spaces or leading zeros. Use TEXT for item codes.")
        number = int(value)
        if not -(2**63) <= number < 2**63:
            raise ValueError("INTEGER exceeds the signed 64-bit range.")
        return number
    if (len(value) > 128 or not REAL.fullmatch(value)):
        raise ValueError("REAL needs unpadded decimal numbers. Use TEXT for codes and exact decimal strings.")
    try:
        decimal = Decimal(value)
        number = float(decimal)
        if not math.isfinite(number) or Decimal(str(number)) != decimal:
            raise ValueError("REAL cannot round-trip this decimal safely. Keep it as TEXT.")
    except (InvalidOperation, OverflowError) as exc:
        raise ValueError("REAL value is outside the supported range.") from exc
    return number


def prepare(db, who, body, download=False):
    shape(body, {"tables", "relationships"}, {"receipt"} if download else ())
    if not isinstance(body["tables"], list) or not 1 <= len(body["tables"]) <= MAX_TABLES:
        raise ValueError(f"Select one to {MAX_TABLES} tables.")
    if not isinstance(body["relationships"], list) or len(body["relationships"]) > 24:
        raise ValueError("Choose up to 24 relationships.")
    tables = {}
    source_ids = set()
    total_rows = total_cells = total_text = 0
    for spec in body["tables"]:
        shape(spec, {"source_id", "version", "name", "columns", "primary_key"})
        table = spec["name"]
        ident(table)
        if table.lower() in {n.lower() for n in tables}:
            raise ValueError("Each SQL table name must be unique, ignoring capitalization.")
        source, sheet, headers, raw_rows = owned_table(db, who, spec["source_id"], spec["version"])
        if spec["source_id"] in source_ids:
            raise ValueError("Select each imported source only once.")
        source_ids.add(spec["source_id"])
        if not isinstance(spec["columns"], list) or not 1 <= len(spec["columns"]) <= MAX_COLUMNS:
            raise ValueError(f"Select one to {MAX_COLUMNS} columns per table.")
        used_names = set()
        used_indexes = set()
        columns = {}
        for col in spec["columns"]:
            shape(col, {"index", "name", "type"})
            index, label, kind = col["index"], col["name"], col["type"]
            ident(label)
            if (type(index) is not int or not 0 <= index < len(headers) or index in used_indexes
                    or label.lower() in used_names or not isinstance(kind, str) or kind not in TYPES):
                raise ValueError("Choose distinct source columns, distinct SQL names, and a supported data type.")
            used_names.add(label.lower())
            used_indexes.add(index)
            columns[label] = {"index": index, "name": label, "type": kind, "header": headers[index]}
        pk = spec["primary_key"]
        if pk is not None and (not isinstance(pk, str) or pk not in columns):
            raise ValueError("Choose a selected primary-key column or no key.")
        if pk is not None and columns[pk]["type"] == "REAL":
            raise ValueError("Use TEXT or INTEGER for primary keys, not approximate decimals.")
        data = []
        skipped = 0
        keys = set()
        for row in raw_rows:
            if row["excluded"] in {"Hidden row", "Subtotal or total label"}:
                skipped += 1
                continue
            if row["excluded"]:
                raise ValueError(f"{table}, {row['location']}: invalid or unavailable source row.")
            values = []
            for label, col in columns.items():
                i = col["index"]
                if str(i) in row["formulas"]:
                    raise ValueError(f"{table}, {row['location']}, {label}: selected formulas cannot be exported.")
                value = row["values"][i] if i < len(row["values"]) else ""
                try:
                    total_text += len(value.encode("utf-8"))
                except UnicodeEncodeError as exc:
                    raise ValueError("A selected cell contains invalid Unicode.") from exc
                if total_text > MAX_TEXT_BYTES:
                    raise ValueError("Selected data exceeds the export text limit.")
                try:
                    values.append(convert(value, col["type"]))
                except ValueError as exc:
                    raise ValueError(f"{table}, {row['location']}, {label}: {exc}") from exc
            if pk is not None:
                key = values[list(columns).index(pk)]
                if key is None or isinstance(key, str) and not key.strip() or key in keys:
                    raise ValueError(f"{table}, {row['location']}: primary key is missing or duplicated.")
                keys.add(key)
            data.append(values)
            total_rows += 1
            total_cells += len(values)
            if total_rows > MAX_ROWS or total_cells > MAX_CELLS:
                raise ValueError("Selected data exceeds the database row or cell limit.")
        tables[table] = {"name": table, "source_id": spec["source_id"], "version": spec["version"],
                         "source": source, "sheet": sheet, "columns": columns, "primary_key": pk,
                         "data": data, "keys": keys, "skipped_count": skipped, "relationships": []}
    seen = set()
    for rel in body["relationships"]:
        shape(rel, {"table", "column", "references_table", "references_column"})
        if any(not isinstance(v, str) for v in rel.values()):
            raise ValueError("Choose valid relationship columns.")
        parent = tables.get(rel["references_table"])
        child = tables.get(rel["table"])
        if not parent or not child or rel["column"] not in child["columns"]:
            raise ValueError("Choose exported tables and columns for a relationship.")
        if (parent["primary_key"] is None or rel["references_column"] != parent["primary_key"]
                or parent["columns"][parent["primary_key"]]["type"] != child["columns"][rel["column"]]["type"]):
            raise ValueError("A relationship must reference a selected primary key with the same data type.")
        relationship_key = (rel["table"], rel["column"])
        if relationship_key in seen:
            raise ValueError("A column can have only one foreign-key relationship.")
        seen.add(relationship_key)
        index = list(child["columns"]).index(rel["column"])
        if any(row[index] is not None and row[index] not in parent["keys"] for row in child["data"]):
            raise ValueError(f"{rel['table']}.{rel['column']}: unmatched foreign-key values. Correct the source or remove this relationship.")
        child["relationships"].append(dict(rel))
    # Bind approval to the exact owner, schema, active revisions, values and order.
    # Recompute in the authenticated download transaction; a stale receipt cannot export.
    signature = hashlib.sha256(json.dumps(
        [list(who), body["tables"], body["relationships"],
         [[t["data"], t["skipped_count"]] for t in tables.values()]],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")).digest()
    receipt = hmac.new(PREVIEW_KEY, signature, "sha256").hexdigest()
    return tables, receipt


def preview(db, who, body):
    tables, receipt = prepare(db, who, body)
    return {"receipt": receipt, "relationships": body["relationships"],
            "tables": [{"name": t["name"], "source_id": t["source_id"], "version": t["version"],
                        "source": t["source"], "sheet": t["sheet"],
                        "columns": list(t["columns"].values()), "primary_key": t["primary_key"],
                        "row_count": len(t["data"]), "skipped_count": t["skipped_count"],
                        "preview": [[None if v is None else str(v)[:240] + ("…" if len(str(v)) > 240 else "")
                                     for v in row] for row in t["data"][:5]]}
                       for t in tables.values()]}


def download(db, who, body):
    tables, receipt = prepare(db, who, body, download=True)
    approved = body.get("receipt")
    if not isinstance(approved, str) or not re.fullmatch(r"[a-f0-9]{64}", approved) or not hmac.compare_digest(receipt, approved):
        raise ValueError("Preview your exact database configuration again before downloading.")
    # An independent in-memory database never includes Omni account or system tables.
    # STRICT tables add a second type defense. All values are parameterized.
    try:
        with closing(sqlite3.connect(":memory:")) as output:
            output.execute("PRAGMA page_size=4096")
            output.execute(f"PRAGMA max_page_count={MAX_DB_BYTES // 4096}")
            output.execute("PRAGMA foreign_keys=ON")
            output.execute("PRAGMA trusted_schema=OFF")
            for table in tables.values():
                parts = [ident(c["name"]) + " " + c["type"]
                         for c in table["columns"].values()]
                if table["primary_key"] is not None:
                    parts.append("PRIMARY KEY (" + ident(table["primary_key"]) + ")")
                for rel in table["relationships"]:
                    parts.append("FOREIGN KEY (" + ident(rel["column"]) + ") REFERENCES "
                                 + ident(rel["references_table"]) + " (" + ident(rel["references_column"])
                                 + ") DEFERRABLE INITIALLY DEFERRED")
                output.execute("CREATE TABLE " + ident(table["name"]) + " (" + ", ".join(parts) + ") STRICT")
            with output:
                for table in tables.values():
                    output.executemany("INSERT INTO " + ident(table["name"]) + " VALUES ("
                                       + ", ".join("?" for _ in table["columns"]) + ")", table["data"])
            if output.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("The exported database has invalid relationships.")
            if output.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("The exported database failed its integrity check.")
            if not hasattr(output, "serialize"):
                raise ValueError("This Python SQLite build cannot serialize a database. Use a supported Python build.")
            payload = output.serialize()
            if len(payload) > MAX_DB_BYTES:
                raise ValueError("The exported database exceeds its storage limit.")
    except (sqlite3.Error, MemoryError) as exc:
        raise ValueError("The database could not be built within the validation and size limits.") from exc
    for table in tables.values():
        store.audit(db, who, "download-standalone-database", table["source_id"])
    return "omni-export.sqlite", payload, "application/vnd.sqlite3"

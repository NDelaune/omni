"""Independent, non-replacing reference imports for Omni's batch queue."""
import base64
import binascii
import json

from extract import MAX_FILE
import store


def publish_one(db, who, body, *, parse_file, default_config, normalize_name, authorize=lambda: None):
    """Parse before locking, then publish in one transaction controlled by the caller.

    Batch imports never replace an active source, even if it was manually mapped.
    A replay of identical active bytes is a no-op and preserves its configuration.
    """
    if not isinstance(body, dict) or set(body) - {"name", "data", "catalog"}:
        raise ValueError("Choose a file with optional catalog labels.")
    name = normalize_name(body.get("name"))
    encoded = body.get("data")
    if not isinstance(encoded, str) or not 0 < len(encoded) <= 4 * ((MAX_FILE + 2) // 3):
        raise ValueError("Choose a nonempty file up to 10 MiB.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("The file could not be read. Select it again.") from exc
    if not 0 < len(data) <= MAX_FILE:
        raise ValueError("Choose a nonempty file up to 10 MiB.")
    metadata = store.validate_catalog(body["catalog"]) if "catalog" in body else None

    was_present = store.head(db, who, name) is not None
    tables = None if was_present else parse_file(name, data)
    table = (next((part for part in tables if not part["hidden"] and part["rows"]), None)
             if tables is not None else None)
    if tables is not None and table is None:
        raise ValueError("This file has no visible table or document section to import.")
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    authorize()
    previous = store.head(db, who, name)
    if previous:
        row = db.execute(
            "SELECT original = ? AS matches, config FROM revisions WHERE source=? AND version=?",
            (data, previous["id"], previous["head"]),
        ).fetchone()
        if not row or not row["matches"]:
            raise ValueError("A different file already uses this name. Rename the file and try again.")
        return {
            "name": name,
            "source_id": previous["id"],
            "version": previous["head"],
            "table": json.loads(row["config"])["table"],
            "status": "unchanged",
        }

    if table is None:
        raise ValueError("The source changed while checking the filename. Try again.")
    config = default_config(table, "reference")
    version = store.publish(db, who, name, data, tables, config, None)
    sid = store.head(db, who, name)["id"]
    if metadata is not None:
        store.set_catalog_entry(db, who, sid, metadata)
    return {"name": name, "source_id": sid, "version": version,
            "table": table["name"], "status": "imported"}

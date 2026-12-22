"""One private header-based count template per store and workspace user."""

import json
import unicodedata
from collections import Counter

FIELDS = ("sku", "quantity", "name", "reorder_at")
REQUIRED = {"sku", "quantity"}
MAX_COLUMNS = 128
# Match the parser's cell bound; only shorter values are saved as template keys.
MAX_HEADER_LENGTH = 32000
MAX_SAVED_HEADER_LENGTH = 256


def initialize(db):
    db.execute("""
      CREATE TABLE IF NOT EXISTS inventory_mappings(
        store_id INTEGER NOT NULL REFERENCES inventory_stores(id) ON DELETE CASCADE,
        tenant TEXT NOT NULL,
        user TEXT NOT NULL,
        template TEXT NOT NULL,
        PRIMARY KEY(store_id,tenant,user)
      )
    """)


def _scope(db, who, store_id):
    if type(store_id) is not int or not 1 <= store_id < 2**63:
        raise ValueError("Select a valid store.")
    if (not isinstance(who, (list, tuple)) or len(who) != 2
            or any(not isinstance(v, str) or not v for v in who)):
        raise ValueError("Select a valid workspace user.")
    if db.execute(
        "SELECT 1 FROM inventory_stores WHERE id=? AND tenant=?",
        (store_id, who[0]),
    ).fetchone() is None:
        raise PermissionError("Store is not available to this workspace.")
    # The API caller must also verify the user's role before using this helper.
    return (store_id, who[0], who[1])


def _header_keys(headers):
    if (not isinstance(headers, list) or not 1 <= len(headers) <= MAX_COLUMNS
            or any(not isinstance(h, str) or len(h) > MAX_HEADER_LENGTH for h in headers)):
        raise ValueError("Choose an imported file with valid column headings.")
    return [_key(h) for h in headers]


def _key(header):
    cleaned = " ".join(unicodedata.normalize("NFKC", header).casefold().split())
    return cleaned if cleaned.isprintable() else ""


def _selected_keys(headers, columns):
    if not isinstance(columns, dict) or set(columns) != set(FIELDS):
        raise ValueError("Choose the item code and quantity columns.")
    times = Counter(headers)
    selected, keys = set(), {}
    for field in FIELDS:
        i = columns[field]
        if i is None and field not in REQUIRED:
            keys[field] = None
            continue
        if type(i) is not int or not 0 <= i < len(headers) or i in selected:
            raise ValueError("Map item code and quantity to different available columns.")
        heading = headers[i]
        if not heading or len(heading) > MAX_SAVED_HEADER_LENGTH or times[heading] != 1:
            raise ValueError("Saved columns need short, nonblank, unique headings in the file.")
        keys[field] = heading
        selected.add(i)
    return keys


def save(db, who, store_id, headers, columns):
    """Store a validated mapping by heading, not by position; caller commits."""
    scope = _scope(db, who, store_id)
    keys = _selected_keys(_header_keys(headers), columns)
    db.execute(
        """INSERT INTO inventory_mappings(store_id,tenant,user,template)
           VALUES(?,?,?,?) ON CONFLICT(store_id,tenant,user)
           DO UPDATE SET template=excluded.template""",
        (*scope, json.dumps(keys, ensure_ascii=False, sort_keys=True)),
    )
    return dict(columns)


def has_template(db, who, store_id):
    """Signal when a private saved layout exists, even if it no longer matches."""
    scope = _scope(db, who, store_id)
    return db.execute(
        "SELECT 1 FROM inventory_mappings WHERE store_id=? AND tenant=? AND user=?",
        scope,
    ).fetchone() is not None


def suggest(db, who, store_id, headers):
    """Resolve the private template or return None if any mapped heading changed."""
    scope = _scope(db, who, store_id)
    keys = _header_keys(headers)
    row = db.execute(
        "SELECT template FROM inventory_mappings WHERE store_id=? AND tenant=? AND user=?",
        scope,
    ).fetchone()
    if row is None:
        return None
    saved = json.loads(row[0])
    locations = {heading: index for index, heading in enumerate(keys)}
    times = Counter(keys)
    result = {}
    for field in FIELDS:
        heading = saved[field]
        if heading is None:
            result[field] = None
        elif times[heading] != 1:
            return None
        else:
            result[field] = locations[heading]
    return result

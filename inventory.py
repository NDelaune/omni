"""Store inventory count snapshots in Omni's SQLite workspace."""
import hashlib
import inventory_identity
import hmac
import secrets
import json
import re
from datetime import UTC, date, datetime, timedelta

MAX_BATCH_ROWS = 5000
LIMIT = 100
# Process-local signing key: restart deliberately invalidates warning receipts.
_WARNING_KEY = secrets.token_bytes(32)
ALIASES = {
    "sku": {"sku", "itemid", "itemcode", "productcode", "barcode", "upc"},
    "name": {"name", "item", "itemname", "product", "productname", "description"},
    "quantity": {"quantity", "qty", "onhand", "stock", "count", "unitsonhand"},
    "reorder_at": {"reorderat", "reorderpoint", "reorderlevel", "minimumstock"},
}


def initialize(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS inventory_stores(
        id INTEGER PRIMARY KEY, tenant TEXT NOT NULL, owner TEXT NOT NULL,
        name TEXT NOT NULL, name_key TEXT NOT NULL, UNIQUE(tenant,owner,name_key)
      );
      CREATE TABLE IF NOT EXISTS inventory_store_access(
        store_id INTEGER NOT NULL REFERENCES inventory_stores(id) ON DELETE CASCADE,
        tenant TEXT NOT NULL, user TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('staff','manager')),
        PRIMARY KEY(store_id,tenant,user),
        FOREIGN KEY(tenant,user) REFERENCES accounts(tenant,user) ON DELETE CASCADE
      );
      CREATE INDEX IF NOT EXISTS inventory_access_user
        ON inventory_store_access(tenant,user,store_id);
      CREATE TABLE IF NOT EXISTS inventory_batches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id INTEGER NOT NULL REFERENCES inventory_stores(id) ON DELETE CASCADE,
        source_id INTEGER NOT NULL, source_version TEXT NOT NULL,
        counted_on TEXT NOT NULL, recorded_at TEXT NOT NULL, import_key TEXT NOT NULL,
        UNIQUE(store_id,import_key),
        FOREIGN KEY(source_id,source_version) REFERENCES revisions(source,version) ON DELETE CASCADE
      );
      CREATE INDEX IF NOT EXISTS inventory_batch_order
        ON inventory_batches(store_id,counted_on DESC,id DESC);
      CREATE INDEX IF NOT EXISTS inventory_batch_source
        ON inventory_batches(source_id,source_version);
      CREATE TABLE IF NOT EXISTS inventory_count_rows(
        batch_id INTEGER NOT NULL REFERENCES inventory_batches(id) ON DELETE CASCADE,
        sku TEXT NOT NULL, item_name TEXT NOT NULL, on_hand INTEGER NOT NULL CHECK(on_hand>=0),
        reorder_at INTEGER CHECK(reorder_at IS NULL OR reorder_at>=0), location TEXT NOT NULL,
        PRIMARY KEY(batch_id,sku)
      );
      CREATE TABLE IF NOT EXISTS inventory_voids(
        batch_id INTEGER PRIMARY KEY REFERENCES inventory_batches(id) ON DELETE RESTRICT,
        store_id INTEGER NOT NULL REFERENCES inventory_stores(id) ON DELETE RESTRICT,
        actor TEXT NOT NULL, reason TEXT NOT NULL, voided_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS inventory_void_store ON inventory_voids(store_id);
      CREATE TRIGGER IF NOT EXISTS inventory_void_no_update BEFORE UPDATE ON inventory_voids
        BEGIN SELECT RAISE(ABORT,'Inventory correction evidence is immutable'); END;
      CREATE TRIGGER IF NOT EXISTS inventory_void_no_delete BEFORE DELETE ON inventory_voids
        BEGIN SELECT RAISE(ABORT,'Inventory correction evidence is immutable'); END;
    """)


def as_id(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise ValueError("Select a store or imported file.")
    return value


def clean_text(value, *, label, limit, required=False):
    if not isinstance(value, str):
        raise ValueError(f"Enter {label}.")
    value = value.strip()
    if len(value) > limit or (value and not value.isprintable()) or (required and not value):
        raise ValueError(f"Enter {label} using up to {limit} printable characters.")
    return value


def stores(db, who):
    tenant, user = who
    return [dict(r) for r in db.execute(
        """SELECT s.id,s.name,CASE WHEN s.owner=? THEN 'owner' ELSE a.role END AS role
           FROM inventory_stores s LEFT JOIN inventory_store_access a
             ON a.store_id=s.id AND a.tenant=s.tenant AND a.user=?
           WHERE s.tenant=? AND (s.owner=? OR a.role IS NOT NULL)
           ORDER BY s.name_key,s.id""",
        (user, user, tenant, user),
    )]


def store_access(db, who, sid, write=False):
    tenant, user = who
    row = db.execute(
        """SELECT s.id,s.name,CASE WHEN s.owner=? THEN 'owner' ELSE a.role END AS role
           FROM inventory_stores s LEFT JOIN inventory_store_access a
             ON a.store_id=s.id AND a.tenant=s.tenant AND a.user=?
           WHERE s.id=? AND s.tenant=? AND (s.owner=? OR a.role IS NOT NULL)""",
        (user, user, as_id(sid), tenant, user),
    ).fetchone()
    if row is None or (write and row["role"] not in {"owner", "staff"}):
        raise PermissionError()
    return dict(row)


def list_store_access(db, who, sid):
    site = owned_store(db, who, sid)
    return [dict(r) for r in db.execute(
        """SELECT user,role FROM inventory_store_access
           WHERE store_id=? AND tenant=? ORDER BY user""",
        (site["id"], who[0]),
    )]


def set_store_access(db, who, sid, user, role):
    site = owned_store(db, who, sid)
    user = clean_text(user, label="the existing account name", limit=128, required=True)
    if role is not None and (not isinstance(role, str) or role not in {"staff", "manager"}):
        raise ValueError("Choose Staff or Manager.")
    if user == who[1]:
        raise ValueError("The store owner already has access.")
    if not db.execute(
        "SELECT 1 FROM accounts WHERE tenant=? AND user=?", (who[0], user)
    ).fetchone():
        raise ValueError("Use an account already provisioned in this workspace.")
    if role is None:
        db.execute(
            "DELETE FROM inventory_store_access WHERE store_id=? AND tenant=? AND user=?",
            (site["id"], who[0], user),
        )
    else:
        db.execute(
            """INSERT INTO inventory_store_access(store_id,tenant,user,role) VALUES(?,?,?,?)
               ON CONFLICT(store_id,tenant,user) DO UPDATE SET role=excluded.role""",
            (site["id"], who[0], user, role),
        )
    return {"user": user, "role": role}


def create_store(db, who, name):
    name = clean_text(name, label="a store name", limit=80, required=True)
    old = db.execute(
        "SELECT id,name FROM inventory_stores WHERE tenant=? AND owner=? AND name_key=?",
        (*who, name.casefold()),
    ).fetchone()
    if old:
        return {**dict(old), "role": "owner"}
    if db.execute("SELECT count(*) FROM inventory_stores WHERE tenant=? AND owner=?", who).fetchone()[0] >= 200:
        raise ValueError("This workspace has reached its 200-store limit.")
    sid = db.execute(
        "INSERT INTO inventory_stores(tenant,owner,name,name_key) VALUES(?,?,?,?)",
        (*who, name, name.casefold()),
    ).lastrowid
    return {"id": sid, "name": name, "role": "owner"}


def owned_store(db, who, sid):
    row = db.execute(
        "SELECT id,name FROM inventory_stores WHERE id=? AND tenant=? AND owner=?",
        (as_id(sid), *who),
    ).fetchone()
    if row is None:
        raise PermissionError()
    return dict(row)


def owned_table(db, who, sid):
    source = db.execute(
        """SELECT s.id,s.name,s.head,s.warning,r.config,r.tables
           FROM sources s JOIN revisions r ON r.source=s.id AND r.version=s.head
           WHERE s.id=? AND s.tenant=? AND s.owner=?""",
        (as_id(sid), *who),
    ).fetchone()
    if not source:
        raise PermissionError()
    if source["warning"]:
        raise ValueError("This file has a failed refresh. Reimport it before saving counts.")
    cfg = json.loads(source["config"])
    feed = cfg.get("approved_feed")
    if feed is not None:
        # A scheduler which stops running cannot leave an old feed eligible for counts.
        moment = datetime.strptime(feed["as_of"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        age = datetime.now(UTC) - moment
        if not timedelta(0) <= age <= timedelta(minutes=feed["max_age_minutes"]):
            raise ValueError("This scheduled feed is stale. Refresh it before saving inventory.")
    table = next((t for t in json.loads(source["tables"]) if t["name"] == cfg["table"]), None)
    if table is None or table["hidden"] or table["name"] in {"Pages", "Paragraphs"}:
        raise ValueError("Choose a file with a visible item table.")
    first = table["rows"][cfg["header"]]
    if first["excluded"]:
        raise ValueError("Select a visible header row in the imported file.")
    return source, cfg, table, first["values"]


def column_candidates(headers):
    """Exact known heading aliases only; no guessing from cell values."""
    normalized = [re.sub(r"[^a-z0-9]", "", s.casefold()) for s in headers]
    return {
        field: [i for i, h in enumerate(normalized) if h in alternatives]
        for field, alternatives in ALIASES.items()
    }


def infer(headers):
    return {
        field: candidates[0] if len(candidates) == 1 else None
        for field, candidates in column_candidates(headers).items()
    }


def describe(db, who, sid):
    source, _, _, headers = owned_table(db, who, sid)
    return {"name": source["name"], "version": source["head"],
            "columns": headers, "suggested": infer(headers),
            "column_candidates": column_candidates(headers)}


def count_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Choose the date the items were counted.")
    day = date.fromisoformat(value)
    if day > date.today() + timedelta(days=1):
        raise ValueError("Enter the date you counted stock, not a future count.")
    return value


def whole_count(value, optional=False):
    if value == "" and optional:
        return None
    if not re.fullmatch(r"[0-9]{1,10}(?:\.0{1,4})?", value):
        raise ValueError("Counts and low-stock thresholds must be whole numbers of zero or more.")
    n = int(value.split(".", 1)[0])
    if n > 1_000_000_000:
        raise ValueError("A count or threshold exceeds the supported limit.")
    return n


def status(quantity, reorder_at):
    if quantity == 0:
        return "out"
    if reorder_at is not None and quantity <= reorder_at:
        return "low"
    return "counted"


def collect(db, who, body):
    site = store_access(db, who, body["store"], write=True)
    counted = count_date(body["counted_on"])
    source, cfg, table, headers = owned_table(db, who, body["source"])
    if body["version"] != source["head"]:
        raise ValueError("The imported file changed. Select it again before saving.")
    columns = body["columns"]
    feed = cfg.get("approved_feed")
    if feed is not None and (
        site["id"] != feed["store_id"] or counted != feed["as_of"][:10] or
        not isinstance(columns, dict) or columns.get("sku") != feed["sku_col"] or
        columns.get("quantity") != feed["quantity_col"]
    ):
        raise ValueError("Use the approved store, UTC snapshot date, and original item/quantity columns.")
    if not isinstance(columns, dict) or set(columns) != set(ALIASES):
        raise ValueError("Choose the item code and quantity columns.")
    selections = [i for i in columns.values() if i is not None]
    if (columns["sku"] is None or columns["quantity"] is None or
            any(type(i) is not int or not 0 <= i < len(headers) for i in selections) or
            len(set(selections)) != len(selections)):
        raise ValueError("Map item code and quantity to different available columns.")
    seen, items = set(), []
    for row in table["rows"][cfg["header"] + 1:cfg["end"]]:
        if row["excluded"] in ("Hidden row", "Subtotal or total label"):
            continue
        def val(field):
            index = columns[field]
            return row["values"][index].strip() if index is not None and index < len(row["values"]) else ""
        try:
            if row["excluded"]:
                raise ValueError("A selected row has an unavailable or invalid value.")
            sku = clean_text(val("sku"), label="an item code", limit=120, required=True)
            if sku in seen:
                raise ValueError("An item code appears twice in this store count.")
            label = clean_text(val("name"), label="an item name", limit=180)
            try:
                quantity = whole_count(val("quantity"))
            except ValueError as exc:
                raise ValueError("Quantity must be a whole number of zero or more. Check the selected quantity column.") from exc
            try:
                reorder_at = whole_count(val("reorder_at"), optional=True)
            except ValueError as exc:
                raise ValueError("Low-stock threshold must be a whole number of zero or more, or blank.") from exc
        except ValueError as exc:
            raise ValueError(f"{row['location']}: {exc}") from exc
        seen.add(sku)
        items.append({"sku": sku, "item_name": label, "on_hand": quantity,
                      "reorder_at": reorder_at, "location": row["location"],
                      "status": status(quantity, reorder_at)})
        if len(items) > MAX_BATCH_ROWS:
            raise ValueError("Use no more than 5,000 items per count file.")
    if not items:
        raise ValueError("No count rows found in the imported file.")
    system = inventory_identity.system_name(body.get("source_system", ""))
    items = inventory_identity.resolve(db, site["id"], system, items)
    return site, source, counted, columns, items


def last_batch(db, store_id):
    return db.execute(
        "SELECT COALESCE(max(id),0) FROM inventory_batches WHERE store_id=?", (store_id,)
    ).fetchone()[0]



def correction_revision(db, store_id):
    return db.execute("SELECT count(*) FROM inventory_voids WHERE store_id=?", (store_id,)).fetchone()[0]


def recent_for_skus(db, store_id):
    return {r["sku"]: r["counted_on"] for r in db.execute(
        """SELECT l.sku, max(b.counted_on) AS counted_on
           FROM inventory_count_rows l JOIN inventory_batches b ON b.id=l.batch_id
           WHERE b.store_id=? AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id) GROUP BY l.sku""",
        (store_id,),
    )}


def quality_review(db, who, body, site, source, counted, columns, items, previous):
    """Compare eligible store counts without treating omitted items as zero.

    A signed receipt binds warning acknowledgement to the same operator, store,
    source revision, mapped rows, count date and observed baseline. The server
    recomputes it under the existing write transaction before any insertion.
    """
    current = [dict(row) for row in db.execute(
        LATEST + " SELECT sku,on_hand,counted_on,recorded_at,source_id,source_version "
        "FROM current ORDER BY sku", (site["id"],),
    )]
    included = {row["sku"]: row for row in items}
    warnings = []
    # Only flag omission for a count at least as recent as all observations.
    # Historic counts and ordinary small partial counts are legitimate.
    omitted = len(current) - sum(row["sku"] in included for row in current)
    if len(current) >= 10 and omitted * 2 > len(current) and counted >= max(row["counted_on"] for row in current):
        warnings.append({
            "code": "many_omitted",
            "message": f"This file omits {omitted} of {len(current)} previously observed items. "
                       "This may be a deliberate partial count. Omitted items will stay unchanged. "
                       "Check that you selected the right store and file.",
        })
    swings = []
    for old in current:
        new = included.get(old["sku"])
        if new is None or counted < old["counted_on"]:
            continue
        delta = abs(new["on_hand"] - old["on_hand"])
        # A percentage alone would flag ordinary changes such as 1 -> 2.
        if delta >= 50 and delta * 100 >= old["on_hand"] * 75:
            swings.append((old["sku"], old["on_hand"], new["on_hand"]))
    if swings:
        example = "; ".join(f"{sku}: {old} to {new}" for sku, old, new in swings[:3])
        warnings.append({
            "code": "large_quantity_change",
            "message": f"{len(swings)} selected item(s) have a large quantity change "
                       f"(at least 50 units and 75% of the previous count). {example}. "
                       "A large adjustment can be correct; check the quantities before saving.",
        })
    if not warnings:
        return warnings, None
    exact = json.dumps([who, site, source["id"], source["head"], counted,
                        columns, body.get("remember_mapping", False), items, previous,
                        correction_revision(db, site["id"]), current, warnings],
                       sort_keys=True, separators=(",", ":")).encode()
    receipt = hmac.new(_WARNING_KEY, exact, hashlib.sha256).hexdigest()
    return warnings, receipt


def preview(db, who, body):
    site, source, counted, columns, items = collect(db, who, body)
    recent = recent_for_skus(db, site["id"])
    previous = last_batch(db, site["id"])
    warnings, receipt = quality_review(db, who, body, site, source, counted, columns, items, previous)
    system = inventory_identity.system_name(body.get("source_system", ""))
    return {"store": site, "file": source["name"], "counted_on": counted,
            "identity_receipt": inventory_identity.receipt(who, site, source, counted, columns, system, items, previous),
            "source_system": system, "mapped_items": len(items) if system else 0,
            "previous": previous, "correction_revision": correction_revision(db, site["id"]),
            "quality_warnings": warnings, "quality_receipt": receipt,
            "item_count": len(items), "out": sum(r["status"] == "out" for r in items),
            "low": sum(r["status"] == "low" for r in items),
            "historical": sum(recent.get(r["sku"], "") > counted for r in items),
            "sample": items[:20]}


def save(db, who, body, now):
    site, source, counted, columns, items = collect(db, who, body)
    identity = json.dumps([source["id"], source["head"], counted, columns], sort_keys=True)
    import_key = hashlib.sha256(identity.encode()).hexdigest()
    previous_row = db.execute(
        "SELECT id FROM inventory_batches WHERE store_id=? AND import_key=?",
        (site["id"], import_key),
    ).fetchone()
    system = inventory_identity.system_name(body.get("source_system", ""))
    if previous_row:
        if db.execute("SELECT 1 FROM inventory_voids WHERE batch_id=?", (previous_row["id"],)).fetchone():
            raise ValueError("This exact saved count was reversed. Import a corrected version before saving another count.")
        inventory_identity.check_duplicate(db, previous_row["id"], system, items)
        return {"batch": previous_row["id"], "item_count": len(items), "duplicate": True}
    if type(body.get("previous")) is not int or body["previous"] != last_batch(db, site["id"]):
        raise ValueError("This store changed since preview. Preview the count again.")
    rev = body.get("correction_revision", 0)
    if type(rev) is not int or rev != correction_revision(db, site["id"]):
        raise ValueError("A store count was reversed since preview. Preview the count again.")
    inventory_identity.verify_receipt(body.get("identity_receipt"),
        inventory_identity.receipt(who, site, source, counted, columns, system, items, body["previous"]))
    warnings, receipt = quality_review(db, who, body, site, source, counted, columns, items, body["previous"])
    supplied = body.get("quality_receipt")
    if warnings or supplied is not None or body.get("quality_acknowledged") is True:
        if (not warnings or body.get("quality_acknowledged") is not True or not isinstance(supplied, str)
                or len(supplied) != 64 or not supplied.isascii()
                or not hmac.compare_digest(supplied, receipt)):
            raise ValueError("Review the import quality warnings and acknowledge them for this exact preview before saving. Preview again if the file changed.")
    batches = db.execute(
        """SELECT COUNT(*) FROM inventory_batches b JOIN inventory_stores s ON b.store_id=s.id
           WHERE s.tenant=? AND s.owner=(SELECT owner FROM inventory_stores WHERE id=?)""",
        (who[0], site["id"]),
    ).fetchone()[0]
    total = db.execute(
        """SELECT COUNT(*) FROM inventory_count_rows l JOIN inventory_batches b ON l.batch_id=b.id
           JOIN inventory_stores s ON b.store_id=s.id WHERE s.tenant=? AND s.owner=(SELECT owner FROM inventory_stores WHERE id=?)""",
        (who[0], site["id"]),
    ).fetchone()[0]
    if batches >= 2000 or total + len(items) > 200_000:
        raise ValueError("The workspace has reached its inventory history limit.")
    batch = db.execute(
        """INSERT INTO inventory_batches(store_id,source_id,source_version,counted_on,recorded_at,import_key)
           VALUES(?,?,?,?,?,?)""",
        (site["id"], source["id"], source["head"], counted, now, import_key),
    ).lastrowid
    db.executemany(
        """INSERT INTO inventory_count_rows(batch_id,sku,item_name,on_hand,reorder_at,location)
           VALUES(?,?,?,?,?,?)""",
        [(batch, r["sku"], r["item_name"], r["on_hand"], r["reorder_at"], r["location"]) for r in items],
    )
    inventory_identity.record(db, batch, items)
    return {"batch": batch, "item_count": len(items), "duplicate": False,
            "quality_reviewed": [warning["code"] for warning in warnings]}


LATEST = """WITH ranked AS (
    SELECT l.sku,l.item_name,l.on_hand,l.reorder_at,l.location,b.counted_on,b.recorded_at,
           b.source_id,b.source_version,s.name AS source,
           ROW_NUMBER() OVER(PARTITION BY l.sku ORDER BY b.counted_on DESC,b.id DESC) AS rank
    FROM inventory_batches b JOIN inventory_count_rows l ON l.batch_id=b.id
    JOIN sources s ON s.id=b.source_id WHERE b.store_id=?
    AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)
  ), current AS (SELECT * FROM ranked WHERE rank=1)"""

def redact_unshared_sources(db, who, records, history):
    # Store assignments authorize saved counts, not source file ownership, grants, or originals.
    source_ids = sorted({row["source_id"] for row in records + history})
    if not source_ids:
        return
    marks = ",".join("?" for _ in source_ids)
    allowed = {
        row["id"] for row in db.execute(
            f"""SELECT s.id FROM sources s
                WHERE s.tenant=? AND s.id IN ({marks})
                  AND (s.owner=? OR EXISTS(
                    SELECT 1 FROM grants g WHERE g.source=s.id AND g.user=? AND g.accepted=1
                  ))""",
            (who[0], *source_ids, who[1], who[1]),
        )
    }
    for row in records + history:
        if row["source_id"] not in allowed:
            row.update(source_id=None, source_version="", source="Restricted source")
            if "location" in row:
                row["location"] = ""



def get_inventory(db, who, body):
    site = store_access(db, who, body["store"])
    query = clean_text(body.get("query", ""), label="a search", limit=120).lower()
    offset = body.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= 200_000:
        raise ValueError("Choose a valid inventory page.")
    attention = body.get("attention", False)
    if type(attention) is not bool:
        raise ValueError("Choose whether to show low-stock items only.")
    summary = dict(db.execute(LATEST + """
      SELECT count(*) AS items, coalesce(sum(on_hand=0),0) AS out,
        coalesce(sum(on_hand>0 AND reorder_at IS NOT NULL AND on_hand<=reorder_at),0) AS low,
        max(counted_on) AS latest_count_date FROM current
      """, (site["id"],)).fetchone())
    records = [dict(r) for r in db.execute(LATEST + """
      SELECT sku,item_name,on_hand,reorder_at,location,counted_on,recorded_at,source_id,source_version,source
      FROM current WHERE (?='' OR instr(lower(sku),?)>0 OR instr(lower(item_name),?)>0)
      AND (?=0 OR on_hand=0 OR (reorder_at IS NOT NULL AND on_hand<=reorder_at))
      ORDER BY sku LIMIT ? OFFSET ?
      """, (site["id"], query, query, query, attention, LIMIT + 1, offset))]
    for row in records:
        row["status"] = status(row["on_hand"], row["reorder_at"])
    history = [dict(r) for r in db.execute("""
      SELECT b.id,b.counted_on,b.recorded_at,b.source_id,b.source_version,s.name AS source,
        (SELECT count(*) FROM inventory_count_rows l WHERE l.batch_id=b.id) AS item_count,
        EXISTS(SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id) AS reversed
      FROM inventory_batches b JOIN sources s ON s.id=b.source_id
      WHERE b.store_id=? ORDER BY b.counted_on DESC,b.id DESC LIMIT 20
      """, (site["id"],))]
    redact_unshared_sources(db, who, records, history)
    return {"store": site, "summary": summary, "rows": records[:LIMIT],
            "offset": offset, "next_offset": offset + LIMIT if len(records) > LIMIT else None,
            "history": history}


def item_history(db, who, body):
    """Return the most recent saved snapshots for one item, never a live balance."""
    site = store_access(db, who, body["store"])
    sku = clean_text(body["sku"], label="an item code", limit=120, required=True)
    # No source metadata is necessary for trend review; store roles may read
    # the counts but do not automatically have access to the original files.
    rows = [dict(r) for r in db.execute("""
      SELECT b.counted_on,b.recorded_at,l.item_name,l.on_hand,l.reorder_at
      FROM inventory_batches b JOIN inventory_count_rows l ON l.batch_id=b.id
      WHERE b.store_id=? AND l.sku=?
      AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)
      ORDER BY b.counted_on DESC,b.id DESC LIMIT ?
      """, (site["id"], sku, LIMIT + 1))]
    for row in rows:
        row["status"] = status(row["on_hand"], row["reorder_at"])
    return {"store": site, "sku": sku, "rows": rows[:LIMIT],
            "has_older": len(rows) > LIMIT}

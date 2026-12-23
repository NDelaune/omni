"""Approved, exact store-and-source scoped product code identities."""
import hashlib
import hmac
import json
import secrets

_KEY = secrets.token_bytes(32)
MAX_RULES = 5000


def initialize(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS inventory_product_identities(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id INTEGER NOT NULL REFERENCES inventory_stores(id) ON DELETE CASCADE,
        source_system TEXT NOT NULL, alternate TEXT NOT NULL, canonical TEXT NOT NULL,
        evidence TEXT NOT NULL, approved_by TEXT NOT NULL, approved_at TEXT NOT NULL,
        revoked_by TEXT, revoked_at TEXT
      );
      CREATE UNIQUE INDEX IF NOT EXISTS product_identity_active
        ON inventory_product_identities(store_id,source_system,alternate)
        WHERE revoked_at IS NULL;
      CREATE TABLE IF NOT EXISTS inventory_identity_provenance(
        batch_id INTEGER NOT NULL REFERENCES inventory_batches(id) ON DELETE CASCADE,
        sku TEXT NOT NULL, original_code TEXT NOT NULL, source_system TEXT NOT NULL,
        identity_id INTEGER NOT NULL REFERENCES inventory_product_identities(id),
        PRIMARY KEY(batch_id,sku)
      );
    """)


def system_name(value, required=False):
    import inventory
    return inventory.clean_text(value, label="a source system name", limit=80, required=required)


def manager_store(db, who, sid):
    import inventory
    site = inventory.store_access(db, who, sid)
    if site["role"] not in {"owner", "manager"}:
        raise PermissionError()
    return site


def active_filter(db):
    # Correction center is independently integrated; old local workspaces
    # without that additive table have no voided batches.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_voids'").fetchone():
        return " AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)"
    return ""


def known_sku(db, sid, sku, *, active_only=False):
    return db.execute("""
      SELECT 1 FROM inventory_count_rows l
      JOIN inventory_batches b ON b.id=l.batch_id
      WHERE b.store_id=? AND l.sku=?
    """ + (active_filter(db) if active_only else "") + " LIMIT 1", (sid, sku)).fetchone() is not None


def store_codes(db, sid, *, active_only=False):
    sql = """SELECT DISTINCT l.sku FROM inventory_count_rows l
      JOIN inventory_batches b ON b.id=l.batch_id WHERE b.store_id=?"""
    return {r[0] for r in db.execute(sql + (active_filter(db) if active_only else ""), (sid,))}


def approve(db, who, body, now):
    import inventory
    sid = manager_store(db, who, body["store"])["id"]
    system = system_name(body["source_system"], required=True)
    alternate = inventory.clean_text(body["alternate"], label="the original item code", limit=120, required=True)
    canonical = inventory.clean_text(body["canonical"], label="the existing Omni item code", limit=120, required=True)
    evidence = inventory.clean_text(body["evidence"], label="a reason or evidence for this match", limit=300, required=True)
    if body.get("confirmed") is not True:
        raise ValueError("Confirm the codes refer to exactly the same product.")
    if not known_sku(db, sid, canonical, active_only=True):
        raise ValueError("The Omni item code must already have a saved count in this store.")
    if alternate != canonical and known_sku(db, sid, alternate):
        raise ValueError("The alternate code already has its own saved inventory history. Resolve it separately; Omni will not merge past counts.")
    current = db.execute(
        """SELECT id,canonical FROM inventory_product_identities
           WHERE store_id=? AND source_system=? AND alternate=? AND revoked_at IS NULL""",
        (sid, system, alternate),
    ).fetchone()
    if current:
        if current["canonical"] != canonical:
            raise ValueError("This source code already has an approved identity. Revoke it before approving a replacement.")
        return {"id": current["id"], "duplicate": True}
    if db.execute("SELECT count(*) FROM inventory_product_identities WHERE store_id=?", (sid,)).fetchone()[0] >= MAX_RULES:
        raise ValueError("This store has reached its product identity history limit.")
    # Canonical targets are already counted and cannot be claimed as alternate codes
    # for a different product. This also prevents active mapping chains and cycles.
    identity = db.execute("""
      INSERT INTO inventory_product_identities
      (store_id,source_system,alternate,canonical,evidence,approved_by,approved_at)
      VALUES(?,?,?,?,?,?,?)
    """, (sid, system, alternate, canonical, evidence, who[1], now)).lastrowid
    return {"id": identity, "duplicate": False}


def revoke(db, who, body, now):
    import inventory
    sid = manager_store(db, who, body["store"])["id"]
    if body.get("confirmed") is not True:
        raise ValueError("Confirm that future count imports should stop using this match.")
    rid = inventory.as_id(body["id"])
    row = db.execute("SELECT revoked_at FROM inventory_product_identities WHERE id=? AND store_id=?", (rid, sid)).fetchone()
    if row is None:
        raise PermissionError()
    if row["revoked_at"] is not None:
        return {"duplicate": True}
    db.execute("UPDATE inventory_product_identities SET revoked_at=?,revoked_by=? WHERE id=?",
               (now, who[1], rid))
    return {"duplicate": False}


def list_identities(db, who, body):
    import inventory
    site = inventory.store_access(db, who, body["store"])
    systems = [r[0] for r in db.execute("""
      SELECT DISTINCT source_system FROM inventory_product_identities
      WHERE store_id=? AND revoked_at IS NULL ORDER BY source_system
    """, (site["id"],))]
    if site["role"] not in {"owner", "manager"}:
        return {"systems": systems, "rules": [], "can_manage": False}
    offset = body.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= MAX_RULES:
        raise ValueError("Choose an available identity page.")
    rules = [dict(r) for r in db.execute("""
      SELECT id,source_system,alternate,canonical,evidence,approved_by,approved_at,revoked_by,revoked_at,
        (SELECT COUNT(*) FROM inventory_identity_provenance WHERE identity_id=i.id) AS count_uses
      FROM inventory_product_identities i WHERE store_id=? ORDER BY id DESC LIMIT 101 OFFSET ?
    """, (site["id"], offset))]
    return {"systems": systems, "rules": rules[:100], "can_manage": True,
            "next_offset": offset + 100 if len(rules)>100 else None}


def resolve(db, sid, system, items):
    if not system:
        return items
    lookup = {r["alternate"]: dict(r) for r in db.execute("""
      SELECT id,alternate,canonical
      FROM inventory_product_identities
      WHERE store_id=? AND source_system=? AND revoked_at IS NULL
    """, (sid, system))}
    seen, normalized = set(), []
    existing = store_codes(db, sid)
    active = store_codes(db, sid, active_only=True)
    for item in items:
        original = item["sku"]
        match = lookup.get(original)
        if match is None:
            raise ValueError(f"{item['location']}: Item code {original} has no approved match in this store and source system.")
        sku = match["canonical"]
        if sku not in active:
            raise ValueError(f"{item['location']}: The approved Omni item no longer has active saved inventory. Review the match before importing.")
        if original != sku and original in existing:
            raise ValueError(f"{item['location']}: This alternate code now has its own count history. Resolve the identity conflict before importing.")
        if sku in seen:
            raise ValueError(f"{item['location']}: Two source rows resolve to the same Omni item. Review the file; Omni will not combine quantities.")
        seen.add(sku)
        normalized.append({**item, "sku": sku, "original_code": original, "source_system": system, "identity_id": match["id"]})
    return normalized


def receipt(who, site, source, counted, columns, system, items, previous):
    if not system:
        return None
    exact = json.dumps([who,site,source["id"],source["head"],counted,columns,system,items,previous],
                       sort_keys=True,separators=(",",":")).encode()
    return hmac.new(_KEY, exact, hashlib.sha256).hexdigest()


def verify_receipt(supplied, expected):
    if expected is None:
        if supplied is not None:
            raise ValueError("The product identity selection changed. Preview again.")
        return
    if not isinstance(supplied, str) or not supplied.isascii() or len(supplied)!=64 or not hmac.compare_digest(supplied,expected):
        raise ValueError("The product identity rules or count changed. Preview the exact source system and codes again.")


def check_duplicate(db, batch, system, items):
    old = [tuple(r) for r in db.execute("""
      SELECT sku,original_code,source_system,identity_id FROM inventory_identity_provenance
      WHERE batch_id=? ORDER BY sku
    """, (batch,))]
    expected = sorted((r["sku"],r["original_code"],system,r["identity_id"]) for r in items) if system else []
    if old != expected:
        raise ValueError("This exact source and date was already saved with a different product identity selection. Do not reinterpret an existing count.")


def record(db, batch, items):
    db.executemany("""
      INSERT INTO inventory_identity_provenance(batch_id,sku,original_code,source_system,identity_id)
      VALUES(?,?,?,?,?)
    """, [(batch,r["sku"],r["original_code"],r["source_system"],r["identity_id"])
           for r in items if "identity_id" in r])

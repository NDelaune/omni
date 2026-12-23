"""Approved, store-scoped movement records. Never overwrite physical counts."""
import hashlib
import hmac
import json
import secrets

import inventory
# Same documented schema as the single-file discrepancy investigator.
HEADERS = ["store_id", "sku", "movement_date", "movement_id", "kind", "quantity"]
SIGNS = {"receipt":1, "sale":-1, "transfer_in":1, "transfer_out":-1,
         "return_in":1, "return_out":-1}

LIMIT = 100
MAX_STORE_ROWS = 100000
MAX_RECONCILE_ROWS = 5000
_PREVIEW_KEY = secrets.token_bytes(32)


def initialize(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS inventory_movement_batches(
        id INTEGER PRIMARY KEY, store_id INTEGER NOT NULL REFERENCES inventory_stores(id) ON DELETE CASCADE,
        source_id INTEGER NOT NULL, source_version TEXT NOT NULL,
        approved_by TEXT NOT NULL, approved_at TEXT NOT NULL, fingerprint TEXT NOT NULL,
        UNIQUE(store_id, source_id, source_version), UNIQUE(id, store_id));
      CREATE TABLE IF NOT EXISTS inventory_movements(
        batch_id INTEGER NOT NULL, store_id INTEGER NOT NULL, movement_id TEXT NOT NULL,
        sku TEXT NOT NULL, movement_date TEXT NOT NULL, kind TEXT NOT NULL
          CHECK(kind IN ('receipt','sale','transfer_in','transfer_out','return_in','return_out')),
        quantity INTEGER NOT NULL CHECK(quantity>=0 AND quantity<=1000000000),
        location TEXT NOT NULL,
        PRIMARY KEY(store_id,movement_id),
        FOREIGN KEY(batch_id,store_id) REFERENCES inventory_movement_batches(id,store_id)
          ON DELETE CASCADE);
      CREATE INDEX IF NOT EXISTS inventory_movement_item_date
        ON inventory_movements(store_id,sku,movement_date,movement_id);
      CREATE INDEX IF NOT EXISTS inventory_movement_date
        ON inventory_movements(store_id,movement_date,movement_id);
    """)


def authorized_store(db, who, body, *, approve=False):
    site = inventory.store_access(db, who, body["store"])
    if approve and site["role"] not in {"owner", "manager"}:
        raise PermissionError()
    return site


def _exact_text(value, label):
    cleaned = inventory.clean_text(value, label=label, limit=120, required=True)
    if cleaned != value:
        raise ValueError(f"{label.capitalize()} must be exact text without outer spaces.")
    return cleaned


def _read_source(db, who, body, site):
    # Only file owners may approve permanent, shared store-ledger facts.
    # A read grant is not authority to publish another uploader's movement records.
    # The caller's store grant and ownership are checked afresh before every save.
    sid = inventory.as_id(body["source"])
    src, cfg, table, headers = inventory.owned_table(db, who, sid)
    if body.get("version") != src["head"]:
        raise ValueError("The movement file changed. Reload it before approval.")
    if (cfg["role"] != "reference" or cfg["header"] != 0 or cfg["end"] != len(table["rows"])
            or len(table["rows"]) < 2 or len(table["rows"]) > inventory.MAX_BATCH_ROWS + 1
            or table["rows"][0]["formulas"] or headers != HEADERS):
        raise ValueError("Use a full Reference table with exact movement headers and 1 to 5,000 rows.")
    seen = set()
    rows = []
    for row in table["rows"][1:]:
        where = row["location"]
        try:
            if row["excluded"] or row["formulas"] or len(row["values"]) != len(HEADERS):
                raise ValueError("Missing, formula-based or excluded movement row.")
            row_store, sku, day, movement_id, kind, amount = row["values"]
            if row_store != str(site["id"]):
                raise ValueError("Every row must belong to the selected store ID.")
            sku = _exact_text(sku, "item code")
            movement_id = _exact_text(movement_id, "movement ID")
            if movement_id in seen:
                raise ValueError("Duplicate movement ID in this file.")
            seen.add(movement_id)
            inventory.count_date(day)
            if kind not in SIGNS or not amount.isascii() or not amount.isdecimal():
                raise ValueError("Invalid movement kind or unsigned whole quantity.")
            quantity = inventory.whole_count(amount)
            rows.append({"sku":sku, "movement_date":day, "movement_id":movement_id,
                         "kind":kind, "quantity":quantity, "location":where})
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError(f"{where}: {exc}") from None
    return src, rows


def _fingerprint(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _token(who, site, src, fingerprint):
    message = json.dumps([list(who), site["id"], src["id"], src["head"], fingerprint],
                         ensure_ascii=False, separators=(",", ":")).encode()
    return hmac.new(_PREVIEW_KEY, message, hashlib.sha256).hexdigest()


def preview(db, who, body):
    site = authorized_store(db, who, body, approve=True)
    src, rows = _read_source(db, who, body, site)
    fingerprint = _fingerprint(rows)
    prior = db.execute(
        """SELECT id,fingerprint FROM inventory_movement_batches
           WHERE store_id=? AND source_id=? AND source_version=?""",
        (site["id"], src["id"], src["head"])).fetchone()
    if prior and prior["fingerprint"] != fingerprint:
        raise ValueError("The previously approved version does not match this file.")
    if not prior:
        collision = db.execute(
            """SELECT movement_id FROM inventory_movements WHERE store_id=?
               AND movement_id IN (SELECT value FROM json_each(?)) LIMIT 1""",
            (site["id"], json.dumps([r["movement_id"] for r in rows]))).fetchone()
        if collision:
            raise ValueError("A movement ID is already approved for this store: "
                             + collision["movement_id"] + ". Resolve the overlap before importing.")
        count = db.execute("SELECT count(*) FROM inventory_movements WHERE store_id=?",
                           (site["id"],)).fetchone()[0]
        if count + len(rows) > MAX_STORE_ROWS:
            raise ValueError("This store has reached its movement ledger limit.")
    return {"store":site, "source":src["id"], "version":src["head"],
            "rows":rows[:LIMIT], "count":len(rows), "truncated":len(rows)>LIMIT,
            "net_units":sum(r["quantity"]*SIGNS[r["kind"]] for r in rows),
            "fingerprint":fingerprint, "already_approved":bool(prior),
            "receipt":_token(who, site, src, fingerprint)}


def save(db, who, body, now):
    # Application route holds BEGIN IMMEDIATE, so validation and inserts are atomic.
    if body.get("confirm") is not True:
        raise ValueError("Confirm publishing the reviewed movement facts to this store's ledger.")
    review = preview(db, who, body)
    receipt = body.get("receipt")
    if not isinstance(receipt, str) or not hmac.compare_digest(receipt, review["receipt"]):
        raise ValueError("Movement preview is stale or missing; review again.")
    if review["already_approved"]:
        return {"saved":0, "already_approved":True}
    src, rows = _read_source(db, who, body, review["store"])
    sid = review["store"]["id"]
    bid = db.execute(
        """INSERT INTO inventory_movement_batches
           (store_id,source_id,source_version,approved_by,approved_at,fingerprint)
           VALUES(?,?,?,?,?,?)""",
        (sid, src["id"], src["head"], who[1], now, review["fingerprint"])).lastrowid
    db.executemany(
        """INSERT INTO inventory_movements
           (batch_id,store_id,movement_id,sku,movement_date,kind,quantity,location)
           VALUES(?,?,?,?,?,?,?,?)""",
        [(bid,sid,r["movement_id"],r["sku"],r["movement_date"],r["kind"],r["quantity"],r["location"])
         for r in rows])
    return {"saved":len(rows), "already_approved":False}


def _facts(db, who, records):
    # Approved movement facts are shared with all assigned store roles; source
    # pointers/row locations remain visible ONLY to accounts with source access.
    tenant, user = who
    visible = {r["id"] for r in db.execute(
        """SELECT s.id FROM sources s WHERE s.tenant=? AND
           (s.owner=? OR EXISTS(SELECT 1 FROM grants g WHERE g.source=s.id
                                        AND g.user=? AND g.accepted=1))""",
        (tenant,user,user))}
    facts = []
    for row in records:
        r = dict(row)
        r["signed"] = r["quantity"] * SIGNS[r["kind"]]
        if r["source_id"] not in visible:
            r.update(source_id=None, source_version=None, location="Restricted or removed source")
        facts.append(r)
    return facts


_SELECT = """SELECT m.movement_id,m.sku,m.movement_date,m.kind,m.quantity,m.location,
                    b.source_id,b.source_version,b.approved_by,b.approved_at
             FROM inventory_movements m JOIN inventory_movement_batches b ON b.id=m.batch_id"""


def listing(db, who, body):
    site = authorized_store(db, who, body)
    query = inventory.clean_text(body.get("query",""), label="a search", limit=120)
    kind = body.get("kind","")
    if not isinstance(kind,str) or (kind and kind not in SIGNS):
        raise ValueError("Choose a movement kind.")
    offset = body.get("offset",0)
    if type(offset) is not int or not 0 <= offset <= MAX_STORE_ROWS:
        raise ValueError("Invalid ledger page.")
    start = body.get("start","")
    end = body.get("end","")
    if not isinstance(start,str) or not isinstance(end,str):
        raise ValueError("Choose valid date filters.")
    if start: inventory.count_date(start)
    if end: inventory.count_date(end)
    if start and end and start>end:
        raise ValueError("Choose a start date before the end date.")
    rows = db.execute(_SELECT + """
        WHERE m.store_id=? AND (?='' OR instr(lower(m.sku),lower(?))>0
          OR instr(lower(m.movement_id),lower(?))>0)
          AND (?='' OR m.kind=?) AND (?='' OR m.movement_date>=?)
          AND (?='' OR m.movement_date<=?)
        ORDER BY m.movement_date DESC,m.movement_id LIMIT ? OFFSET ?""",
        (site["id"],query,query,query,kind,kind,start,start,end,end,LIMIT+1,offset)).fetchall()
    return {"store":site, "rows":_facts(db,who,rows[:LIMIT]),
            "next_offset":offset+LIMIT if len(rows)>LIMIT else None}


def reconcile(db, who, body):
    site = authorized_store(db, who, body)
    sku = _exact_text(body["sku"], "item code")
    result = {"store":site,"sku":sku,"opening":None,"actual":None,"expected":None,
              "net_movement":None,"variance":None,"trace":[],"reasons":[]}
    def unknown(reason):
        result["reasons"].append(reason)
        return result
    try:
        opening, closing = (inventory.count_date(body[key]) for key in ("opening_date","closing_date"))
        if opening >= closing:
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        return unknown("Choose two distinct saved count dates in order.")
    # In integrated builds, a voided count may never be used for reconciliation.
    # The table is absent only in older/minimal workspaces before correction support.
    active = ""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_voids'").fetchone():
        active = " AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)"
    snapshots = []
    for day in (opening,closing):
        rows = db.execute("""SELECT l.on_hand FROM inventory_count_rows l
            JOIN inventory_batches b ON b.id=l.batch_id
            WHERE b.store_id=? AND l.sku=? AND b.counted_on=?""" + active + " LIMIT 2",
            (site["id"],sku,day)).fetchall()
        if len(rows) != 1:
            return unknown("A selected date has no unique active saved item count.")
        snapshots.append(rows[0]["on_hand"])
    result.update(opening=snapshots[0],actual=snapshots[1])
    if body.get("complete") is not True or body.get("boundaries_clear") is not True:
        return unknown("Confirm all movement evidence for the item and interval is approved in the ledger, and neither count date has movements.")
    if db.execute("""SELECT 1 FROM inventory_movements
        WHERE store_id=? AND sku=? AND movement_date IN (?,?) LIMIT 1""",
        (site["id"],sku,opening,closing)).fetchone():
        return unknown("Ledger contains a movement on a count date; sequence is unknown.")
    rows = db.execute(_SELECT + """
        WHERE m.store_id=? AND m.sku=? AND m.movement_date>? AND m.movement_date<?
        ORDER BY m.movement_date,m.movement_id LIMIT ?""",
        (site["id"],sku,opening,closing,MAX_RECONCILE_ROWS+1)).fetchall()
    if len(rows)>MAX_RECONCILE_ROWS:
        return unknown("Too many movements for this comparison; choose a shorter interval.")
    trace = _facts(db,who,rows)
    net = sum(r["signed"] for r in trace)
    expected = snapshots[0] + net
    if expected < 0:
        return unknown("Approved movement evidence implies negative expected stock; verify completeness and units.")
    result.update(net_movement=net,expected=expected,variance=snapshots[1]-expected,trace=trace)
    return result

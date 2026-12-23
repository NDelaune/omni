"""Append-only reversal of one explicitly reviewed count batch."""
import hashlib
import hmac
import json
import secrets

import inventory
import store

_KEY = secrets.token_bytes(32)
PAGE = 100


def manager_store(db, who, store_id):
    site = inventory.store_access(db, who, store_id)
    if site["role"] not in {"owner", "manager"}:
        raise PermissionError()
    return site


def history(db, who, body):
    site = manager_store(db, who, body["store"])
    offset = body.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= 200_000:
        raise ValueError("Choose a valid correction history page.")
    rows = [dict(r) for r in db.execute("""
      SELECT b.id,b.counted_on,b.recorded_at,b.source_id,b.source_version,s.name AS source,
        (SELECT count(*) FROM inventory_count_rows l WHERE l.batch_id=b.id) AS item_count,
        v.actor,v.reason,v.voided_at
      FROM inventory_batches b JOIN sources s ON s.id=b.source_id
      LEFT JOIN inventory_voids v ON v.batch_id=b.id
      WHERE b.store_id=? ORDER BY b.counted_on DESC,b.id DESC LIMIT ? OFFSET ?
      """, (site["id"], PAGE + 1, offset))]
    inventory.redact_unshared_sources(db, who, [], rows)
    return {"store": site, "rows": rows[:PAGE], "offset": offset,
            "next_offset": offset + PAGE if len(rows) > PAGE else None}


def target(db, who, body):
    site = manager_store(db, who, body["store"])
    batch = inventory.as_id(body["batch"])
    record = db.execute(
        "SELECT id,counted_on FROM inventory_batches WHERE id=? AND store_id=?",
        (batch, site["id"]),
    ).fetchone()
    if record is None:
        raise PermissionError()
    reason = inventory.clean_text(body.get("reason"), label="the reason for correcting this count",
                                  limit=240, required=True)
    return site, dict(record), reason


def preview(db, who, body):
    site, batch, reason = target(db, who, body)
    bid = batch["id"]
    if db.execute("SELECT 1 FROM inventory_voids WHERE batch_id=?", (bid,)).fetchone():
        raise ValueError("This count is already reversed.")
    # For every SKU in the target, review the two newest eligible observations.
    # An older count must not overwrite later counts. No fallback means unknown.
    rows = [dict(r) for r in db.execute("""
      WITH ranked AS (
        SELECT l.sku,l.on_hand,b.id AS batch,b.counted_on,
               row_number() OVER(PARTITION BY l.sku ORDER BY b.counted_on DESC,b.id DESC) AS rank
        FROM inventory_count_rows l JOIN inventory_batches b ON b.id=l.batch_id
        JOIN inventory_count_rows target ON target.batch_id=? AND target.sku=l.sku
        WHERE b.store_id=? AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)
      )
      SELECT sku,on_hand,batch,counted_on,rank FROM ranked WHERE rank<=2 ORDER BY sku,rank
      """, (bid, site["id"]))]
    if not rows:
        raise ValueError("There are no saved count rows available to reverse.")
    current = {r["sku"]: r for r in rows if r["rank"] == 1}
    fallback = {r["sku"]: r for r in rows if r["rank"] == 2}
    affected = []
    unknown = 0
    for sku, r in current.items():
        if r["batch"] != bid:
            continue
        f = fallback.get(sku)
        unknown += f is None
        affected.append({"sku": sku, "before": r["on_hand"], "before_date": r["counted_on"],
                         "after": f["on_hand"] if f else None,
                         "after_date": f["counted_on"] if f else None})
    before = [who, site["id"], batch, reason, inventory.last_batch(db, site["id"]),
              inventory.correction_revision(db, site["id"]), rows]
    receipt = hmac.new(_KEY, json.dumps(before, separators=(",", ":"), sort_keys=True).encode(),
                       hashlib.sha256).hexdigest()
    return {"store": site, "batch": bid, "counted_on": batch["counted_on"], "reason": reason,
            "total": len(current), "changed": len(affected), "unknown": unknown,
            "unchanged": len(current)-len(affected), "sample": affected[:20], "receipt": receipt}


def save(db, who, body, now):
    # Application.route holds BEGIN IMMEDIATE through the entire check + insert.
    site, batch, reason = target(db, who, body)
    supplied = body.get("receipt")
    if body.get("confirm") is not True or not isinstance(supplied, str) or len(supplied) != 64 or not supplied.isascii():
        raise ValueError("Preview and explicitly confirm the correction first.")
    existing = db.execute("SELECT actor,reason,voided_at FROM inventory_voids WHERE batch_id=?",
                          (batch["id"],)).fetchone()
    if existing:
        if existing["actor"] == who[1] and existing["reason"] == reason:
            return {"batch": batch["id"], "duplicate": True, "voided_at": existing["voided_at"]}
        raise ValueError("This count has already been reversed. Review correction history.")
    review = preview(db, who, body)
    if not hmac.compare_digest(review["receipt"], supplied):
        raise ValueError("The store, reason, or reviewed counts changed. Preview this correction again.")
    db.execute("INSERT INTO inventory_voids(batch_id,store_id,actor,reason,voided_at) VALUES(?,?,?,?,?)",
               (batch["id"], site["id"], who[1], reason, now))
    store.audit(db, who, "reverse-inventory-count")
    return {"batch": batch["id"], "duplicate": False, "voided_at": now,
            "changed": review["changed"], "unknown": review["unknown"]}

"""Read-only cross-store allocation ideas from authorized saved counts."""
import json
from collections import defaultdict
from datetime import date, timedelta

MAX_CANDIDATES = 20000
MAX_SUGGESTIONS = 100


def plan(db, allowed_stores, body, *, today=None):
    days = body.get("days", 7)
    if type(days) is not int or not 1 <= days <= 30:
        raise ValueError("Choose 1 to 30 days for recent counts.")
    today = today or date.today()
    # A count exactly days old is overdue under stock_review's definition.
    cutoff = (today - timedelta(days=days)).isoformat()
    stores = {s["id"]: s["name"] for s in allowed_stores}
    result = {"days": days, "cutoff": cutoff, "as_of": today.isoformat(),
              "stores": len(stores), "rows": [], "truncated": False}
    if len(stores) < 2:
        return result

    # Rank FIRST: never replace a newer incomplete, future, or stale observation
    # with an older eligible count. Authorization is applied before ranking.
    records = db.execute("""
      WITH ranked AS (
        SELECT b.store_id,l.sku,l.item_name,l.on_hand,l.reorder_at,b.counted_on,
            row_number() OVER(PARTITION BY b.store_id,l.sku
                             ORDER BY b.counted_on DESC,b.id DESC) AS rank
        FROM inventory_batches b JOIN inventory_count_rows l ON l.batch_id=b.id
        WHERE b.store_id IN (SELECT value FROM json_each(?))
        AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)
      )
      SELECT store_id,sku,item_name,on_hand,reorder_at,counted_on
      FROM ranked WHERE rank=1 AND counted_on>? AND counted_on<=?
        AND reorder_at IS NOT NULL AND trim(item_name)<>''
      ORDER BY sku,item_name,store_id LIMIT ?
    """, (json.dumps(list(stores)), cutoff, today.isoformat(), MAX_CANDIDATES + 1)).fetchall()
    if len(records) > MAX_CANDIDATES:
        raise ValueError("Too many eligible item counts. Use Stock review for this workspace.")
    groups = defaultdict(list)
    for row in records:
        groups[(row["sku"],row["item_name"])].append(row)
    rows = result["rows"]
    for (sku, item), group in groups.items():
        donors = sorted(
            ([r, r["on_hand"] - r["reorder_at"] - 1] for r in group
             if r["on_hand"] > r["reorder_at"] + 1),
            key=lambda x: (-x[1],x[0]["store_id"]))
        recipients = sorted(
            (r for r in group if r["on_hand"] <= r["reorder_at"]),
            key=lambda r: (r["on_hand"],r["store_id"]))
        for recipient in recipients:
            need = recipient["reorder_at"] + 1 - recipient["on_hand"]
            received = 0
            for donor in donors:
                if need == 0:
                    break
                supply, available = donor
                units = min(need, available)
                if units <= 0:
                    continue
                if len(rows) >= MAX_SUGGESTIONS:
                    result["truncated"] = True
                    return result
                donor_before = supply["on_hand"] - (supply["on_hand"] - supply["reorder_at"] - 1 - available)
                recipient_before = recipient["on_hand"] + received
                rows.append({
                    "sku": sku, "item": item, "units": units,
                    "donor": stores[supply["store_id"]],
                    "recipient": stores[recipient["store_id"]],
                    "donor_date": supply["counted_on"],
                    "recipient_date": recipient["counted_on"],
                    "donor_before": donor_before,
                    "donor_after": donor_before - units,
                    "donor_threshold": supply["reorder_at"],
                    "recipient_before": recipient_before,
                    "recipient_after": recipient_before + units,
                    "recipient_threshold": recipient["reorder_at"],
                })
                donor[1] -= units
                need -= units
                received += units
    return result

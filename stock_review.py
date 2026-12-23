"""One review list for low, zero, or dated item counts the operator may see."""
import json
from datetime import date, timedelta
import inventory

PAGE = 100
FLAGS = {"any", "out", "low", "overdue"}


def review(db, allowed_stores, body, *, today=None):
    available = {s["id"]: s["name"] for s in allowed_stores}
    only = body.get("store")
    if only is not None:
        only = inventory.as_id(only)
        if only not in available:
            raise PermissionError()
        available = {only: available[only]}
    days = body.get("days", 7)
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("Choose 1 to 90 days for an overdue count.")
    flag = body.get("flag", "any")
    if not isinstance(flag, str) or flag not in FLAGS:
        raise ValueError("Choose low, out of stock, or overdue.")
    offset = body.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= 1_000_000:
        raise ValueError("Choose a valid review page.")
    today = today or date.today()
    cutoff = (today - timedelta(days=days)).isoformat()
    cte = """WITH ranked AS (
        SELECT b.store_id,l.sku,l.item_name,l.on_hand,l.reorder_at,b.counted_on,
           row_number() OVER (PARTITION BY b.store_id,l.sku ORDER BY b.counted_on DESC,b.id DESC) AS rank
        FROM inventory_batches b JOIN inventory_count_rows l ON l.batch_id=b.id
        WHERE b.store_id IN (SELECT value FROM json_each(?))
        AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)
    ), flagged AS (
        SELECT store_id,sku,item_name,on_hand,reorder_at,counted_on,
          on_hand=0 AS out, (on_hand>0 AND reorder_at IS NOT NULL AND on_hand<=reorder_at) AS low,
          counted_on<=? AS overdue
        FROM ranked WHERE rank=1
    )"""
    scope = (json.dumps(list(available)), cutoff)
    summary = dict(db.execute(cte + """
      SELECT count(*) AS rows, coalesce(sum(out OR low OR overdue),0) AS flagged,
        coalesce(sum(out),0) AS out,coalesce(sum(low),0) AS low,coalesce(sum(overdue),0) AS overdue
      FROM flagged
    """, scope).fetchone())
    rows = [dict(r) for r in db.execute(cte + """
      SELECT * FROM flagged
      WHERE (?='any' AND (out OR low OR overdue)) OR (?='out' AND out)
        OR (?='low' AND low) OR (?='overdue' AND overdue)
      ORDER BY out DESC,low DESC,counted_on,store_id,sku LIMIT ? OFFSET ?
    """, (*scope, flag, flag, flag, flag, PAGE + 1, offset))]
    for row in rows:
        row["store"] = available[row["store_id"]]
    return {"summary": summary, "rows": rows[:PAGE], "days": days, "cutoff": cutoff,
            "next_offset": offset + PAGE if len(rows) > PAGE else None}

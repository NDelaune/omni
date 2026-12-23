"""Read-only reconciliation of two saved inventory snapshots with explicit movement evidence."""
import json

import inventory
import store

HEADERS = ["store_id", "sku", "movement_date", "movement_id", "kind", "quantity"]
SIGNS = {"receipt": 1, "sale": -1, "transfer_in": 1, "transfer_out": -1,
         "return_in": 1, "return_out": -1}


def reconcile(db, who, body):
    site = inventory.store_access(db, who, body["store"])
    sku = inventory.clean_text(body["sku"], label="an item code", limit=120, required=True)
    sid = inventory.as_id(body["source"])
    sources = store.visible(db, who, sid)
    if not sources:
        raise PermissionError()
    src = sources[0]
    result = {"store": site, "sku": sku, "source": {"id": sid, "name": src["name"], "version": src["head"]},
              "opening": None, "closing": None, "net_movement": None,
              "expected": None, "actual": None, "variance": None, "trace": [], "reasons": []}

    def unknown(reason):
        result["reasons"].append(reason)
        return result

    if body.get("version") != src["head"]:
        return unknown("The movement file changed; reload and select its current version.")
    if src["warning"]:
        return unknown("The movement file has a failed refresh. Reimport and verify the evidence.")
    try:
        opening, closing = (inventory.count_date(body[key]) for key in ("opening_date", "closing_date"))
        if opening >= closing:
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        return unknown("Choose two distinct count dates with the opening count first.")
    result.update(opening_date=opening, closing_date=closing)
    snapshots = []
    for day in (opening, closing):
        rows = db.execute(
            """SELECT l.on_hand FROM inventory_count_rows l JOIN inventory_batches b ON b.id=l.batch_id
               WHERE b.store_id=? AND l.sku=? AND b.counted_on=?
               AND NOT EXISTS (SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id) LIMIT 2""",
            (site["id"], sku, day),
        ).fetchall()
        if len(rows) != 1:
            return unknown("A selected date has no unique saved item count. Missing or multiple same-day snapshots cannot be reconciled.")
        snapshots.append(rows[0]["on_hand"])
    result.update(opening=snapshots[0], closing=snapshots[1], actual=snapshots[1])
    if body.get("complete") is not True or body.get("boundaries_clear") is not True:
        return unknown("Confirm complete, non-overlapping evidence for the chosen store/item interval and no movements on either count date.")
    cfg = json.loads(src["config"])
    tables = json.loads(src["tables"])
    table = next((t for t in tables if t["name"] == cfg["table"]), None)
    if (cfg["role"] != "reference" or table is None or table["hidden"] or
            cfg["header"] != 0 or cfg["end"] != len(table["rows"]) or len(table["rows"]) > inventory.MAX_BATCH_ROWS + 1):
        return unknown("Use a full, visible Reference movement table with at most 5,000 movement rows.")
    rows = table["rows"]
    if not rows or rows[0]["excluded"] or rows[0]["formulas"] or rows[0]["values"] != HEADERS:
        return unknown("Movement headers must exactly match the documented schema and order.")
    seen = set()
    trace = []
    net = 0
    for row in rows[1:]:
        location = row["location"]
        try:
            if row["excluded"] or row["formulas"] or len(row["values"]) != len(HEADERS):
                raise ValueError("Missing, formula-based or excluded movement row.")
            row_store, row_sku, day, movement_id, kind, amount = row["values"]
            if (not row_store.isascii() or not row_store.isdecimal() or len(row_store) > 19 or
                    str(inventory.as_id(int(row_store))) != row_store):
                raise ValueError("Invalid store ID.")
            if inventory.clean_text(row_sku, label="an item code", limit=120, required=True) != row_sku:
                raise ValueError("Item code must be exact text.")
            if inventory.clean_text(movement_id, label="a movement ID", limit=120, required=True) != movement_id:
                raise ValueError("Movement ID must be exact text.")
            if movement_id in seen:
                raise ValueError("Duplicate movement ID; overlapping evidence.")
            seen.add(movement_id)
            inventory.count_date(day)
            if kind not in SIGNS or not amount.isascii() or not amount.isdecimal():
                raise ValueError("Invalid movement kind or unsigned whole quantity.")
            quantity = inventory.whole_count(amount)
            if (int(row_store), row_sku) != (site["id"], sku):
                continue
            if day in (opening, closing):
                raise ValueError("Movement on a count date; sequence is unknown.")
            if opening < day < closing:
                signed = quantity * SIGNS[kind]
                net += signed
                trace.append({"location": location, "movement_id": movement_id,
                              "date": day, "kind": kind, "quantity": quantity, "signed": signed})
        except (ValueError, TypeError, AttributeError) as exc:
            return unknown(f"{location}: {exc}")
    expected = snapshots[0] + net
    if expected < 0:
        return unknown("Movement evidence implies negative expected stock; check coverage and units.")
    result.update(net_movement=net, expected=expected, variance=snapshots[1] - expected, trace=trace)
    return result

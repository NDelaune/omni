"""Read-only, manager-reviewed reorder estimates from a complete sales window."""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import re

import inventory


MAX_MOVEMENTS = 5000


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Choose valid history dates.")
    return date.fromisoformat(value)


def _int(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Choose {label} from {low} to {high} days.")
    return value


def _ceil(n, d):
    return (n + d - 1) // d


def _display(n, d):
    return str((Decimal(n) / Decimal(d)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def forecast(db, who, body, *, today=None):
    # Store ownership or an active manager assignment is checked on every call.
    site = inventory.store_access(db, who, body["store"])
    if site["role"] not in {"owner", "manager"}:
        raise PermissionError()
    sku = inventory.clean_text(body.get("sku"), label="the exact item code", limit=120, required=True)
    if sku != body["sku"]:
        raise ValueError("Use the exact item code without extra spaces.")
    today = today or date.today()
    start, end = _date(body.get("start")), _date(body.get("end"))
    days = (end - start).days + 1
    if not 14 <= days <= 90:
        raise ValueError("Choose a completed history interval of 14 to 90 days.")
    lead = _int(body.get("lead_days"), 1, 90, "supplier lead time")
    buffer = _int(body.get("buffer_days"), 0, 30, "extra stock coverage")
    result = {
        "store": site, "sku": sku, "as_of": today.isoformat(),
        "start": start.isoformat(), "end": end.isoformat(), "days": days,
        "lead_days": lead, "buffer_days": buffer,
        "status": "unknown", "reasons": [], "flags": [], "counted_on": None,
        "on_hand": None, "reorder_at": None, "sales_units": None,
        "sales_per_day": None, "lead_demand_units": None, "target_units": None,
        "suggested_order_units": None, "stock_days_estimate": None,
        "recent_week_sales": None, "prior_week_sales": None,
        "movement_rows": None, "sales_days": None,
    }

    def unknown(reason):
        result["reasons"].append(reason)
        return result

    # Do not take an arbitrary "latest" row when multiple active counts share its date.
    records = db.execute("""SELECT l.on_hand,l.reorder_at,b.counted_on
        FROM inventory_count_rows l JOIN inventory_batches b ON l.batch_id=b.id
        WHERE b.store_id=? AND l.sku=?
          AND NOT EXISTS(SELECT 1 FROM inventory_voids v WHERE v.batch_id=b.id)
        ORDER BY b.counted_on DESC,b.id DESC LIMIT 2""", (site["id"], sku)).fetchall()
    if not records:
        return unknown("No active saved physical count matches this item.")
    latest = records[0]
    if len(records) == 2 and records[1]["counted_on"] == latest["counted_on"]:
        return unknown("Several active counts share the latest date. Review and correct the counts first.")
    result.update(counted_on=latest["counted_on"], on_hand=latest["on_hand"], reorder_at=latest["reorder_at"])
    if latest["counted_on"] != today.isoformat():
        return unknown("A current physical count dated today is required; this count may be stale or future-dated.")
    if result["on_hand"] == 0:
        result["flags"].append("The current physical count is zero.")
    elif result["reorder_at"] is not None and result["on_hand"] <= result["reorder_at"]:
        result["flags"].append("The current count is at or below its saved reorder point.")
    if end != today - timedelta(days=1):
        return unknown("History must end yesterday. A stale or unfinished sales window cannot support a forecast.")
    if body.get("complete") is not True:
        return unknown("Confirm that all sales (including days without sales) for this exact item and store are covered by the approved ledger.")
    if body.get("available") is not True:
        return unknown("Confirm the item was available for sale throughout the history window; stockouts or missing availability evidence can hide demand.")
    if body.get("count_current") is not True:
        return unknown("Confirm today's count is current and no stock movements occurred after it.")
    if db.execute("""SELECT 1 FROM inventory_movements WHERE store_id=? AND sku=?
        AND movement_date=? LIMIT 1""",(site["id"], sku, today.isoformat())).fetchone():
        return unknown("A movement is recorded today and the ledger cannot establish its order relative to today's count. Forecast withheld.")
    rows = db.execute("""SELECT movement_date,kind,quantity FROM inventory_movements
        WHERE store_id=? AND sku=? AND movement_date>=? AND movement_date<=?
        ORDER BY movement_date,movement_id LIMIT ?""", (site["id"], sku, start.isoformat(),
        end.isoformat(), MAX_MOVEMENTS + 1)).fetchall()
    if len(rows) > MAX_MOVEMENTS:
        return unknown("This item has too many movement records for the review limit; use a shorter history interval.")
    result["movement_rows"] = len(rows)
    # Forecast gross unit sales only, not receipts, transfers, returns, or count changes.
    # A confirmed day with no sale records contributes zero observed sales.
    daily = {}
    non_sales_out = 0
    for row in rows:
        if row["kind"] == "sale":
            daily[row["movement_date"]] = daily.get(row["movement_date"], 0) + row["quantity"]
        elif row["kind"] in ("transfer_out", "return_out"):
            non_sales_out += row["quantity"]
    units = sum(daily.values())
    recent_start = end - timedelta(days=6)
    prior_start = recent_start - timedelta(days=7)
    recent = sum(v for d,v in daily.items() if recent_start.isoformat() <= d <= end.isoformat())
    prior = sum(v for d,v in daily.items() if prior_start.isoformat() <= d < recent_start.isoformat())
    result.update(sales_units=units, sales_per_day=_display(units, days),
                  recent_week_sales=recent, prior_week_sales=prior,
                  sales_days=sum(v > 0 for v in daily.values()))
    if non_sales_out:
        result["flags"].append("Transfers or stock returns out occurred. These are not forecast as sales; plan them separately.")
    if units <= 0:
        return unknown("The reviewed window has no observed sales. A reliable demand or reorder recommendation cannot be calculated from this history.")
    if recent >= max(5, prior * 2):
        result["flags"].append("Recent weekly sales at least doubled or increased from zero; review the demand spike.")
    elif prior >= 5 and recent * 2 <= prior:
        result["flags"].append("Recent weekly sales fell by at least half; review the demand drop.")
    if result["sales_days"] < 3:
        result["flags"].append("Sales occurred on fewer than three days; the estimate may be unreliable.")
    lead_units = _ceil(units * lead, days)
    target = _ceil(units * (lead + buffer), days)
    order = max(0, target - result["on_hand"])
    if result["on_hand"] < lead_units:
        result["flags"].append("The current count may not cover expected sales until the supplier lead time.")
    result.update(status="estimate", lead_demand_units=lead_units, target_units=target,
                  suggested_order_units=order, stock_days_estimate=_display(result["on_hand"] * days, units))
    return result

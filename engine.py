"""Deterministic reconciliation for one caller's authorized source versions."""

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext

VERSION = "po-receipt/3"
FIELDS = (
    "supplier",
    "po",
    "line",
    "sku",
    "quantity",
    "unit",
    "pack",
    "event",
    "kind",
    "warehouse",
    "description",
)
REQUIRED = {
    "orders": ("supplier", "po", "line", "sku", "quantity", "unit"),
    "receipts": ("supplier", "po", "line", "sku", "event", "quantity", "unit"),
    "sales": ("supplier", "sku", "event", "kind", "quantity", "unit"),
    "reference": (),
}


def validate_scope(scope):
    if not isinstance(scope, dict) or set(scope) != {"start", "end", "warehouses"}:
        raise ValueError("Supply start and end dates and a warehouse list.")
    for key in ("start", "end"):
        value = scope[key]
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use ISO calendar dates for the reporting period.")
        date.fromisoformat(value)
    warehouses = scope["warehouses"]
    if scope["end"] < scope["start"]:
        raise ValueError("End date precedes start date.")
    if (
        not isinstance(warehouses, list)
        or not 1 <= len(warehouses) <= 100
        or any(
            not isinstance(w, str) or not w.strip() or len(w) > 100 for w in warehouses
        )
    ):
        raise ValueError("Supply between 1 and 100 named warehouses.")
    names = [w.strip() for w in warehouses]
    if len({w.casefold() for w in names}) != len(names):
        raise ValueError("List each warehouse once.")
    return {
        "start": scope["start"],
        "end": scope["end"],
        "warehouses": sorted(names, key=str.casefold),
    }


def receipt_rows_for_coverage(source):
    cfg = source["config"]
    table = next((t for t in source["tables"] if t["name"] == cfg["table"]), None)
    if table is None or cfg["header"] != 0 or cfg["end"] != len(table["rows"]):
        return None
    return table["rows"][1:]


def receipt_coverage(receipts, expected):
    scoped = any("receipt_scope" in s["config"] for s in receipts)
    if expected is None:
        return {
            "expected": None,
            "covered": [],
            "missing": [],
            "problems": [],
            "warehouses": [],
            "mode": "scope required" if scoped else "file declaration",
            "complete": bool(receipts)
            and not scoped
            and all(
                s["config"].get("complete") is True
                and not s["warning"]
                and bool(receipt_rows_for_coverage(s))
                for s in receipts
            ),
        }
    names = {w.casefold(): w for w in expected["warehouses"]}
    evidence, problems = defaultdict(list), []

    def problem(source, reason):
        problems.append(
            {"id": source["id"], "source": source["name"], "reason": reason}
        )

    for source in receipts:
        cfg = source["config"]
        scope = cfg.get("receipt_scope")
        if source["warning"]:
            problem(source, "Latest refresh failed")
            continue
        if not scope:
            problem(source, "Receipt scope missing")
            continue
        if (scope["start"], scope["end"]) != (expected["start"], expected["end"]):
            problem(source, "Receipt period differs from close")
            continue
        supplied = {w.casefold() for w in scope["warehouses"]}
        if supplied - names.keys():
            problem(source, "Receipt scope includes a warehouse outside the close")
            continue
        raw_rows = receipt_rows_for_coverage(source)
        if raw_rows is None:
            problem(source, "Select the full receipt export with its header first")
            continue
        rows = [
            row for row in raw_rows
            if row["excluded"] not in ("Subtotal or total label", "Hidden row")
        ]
        kind = "export_received"
        if not raw_rows and len(supplied) == 1:
            # Publishing the full, header-only source with one explicit scope
            # records the operator's declaration of zero; not independent proof.
            witnessed, kind = supplied, "zero_confirmed"
        elif not rows:
            problem(source, "Zero receipts need a full header-only export for one warehouse")
            continue
        else:
            idx = cfg["columns"].get("warehouse")
            if len(supplied) > 1 and idx is None:
                problem(source, "Map the warehouse column for a multi-warehouse export")
                continue
            witnessed = supplied if idx is None else {
                row["values"][idx].strip().casefold()
                for row in rows if idx < len(row["values"])
            }
            if idx is not None and (
                witnessed - supplied or any(idx >= len(row["values"]) for row in rows)
            ):
                problem(source, "A receiving row has an unverified warehouse")
                continue
        for key in witnessed:
            evidence[key].append({
                "id": source["id"], "source": source["name"],
                "version": source["version"], "status": kind,
            })
    states = []
    for key in sorted(names):
        sources = evidence[key]
        kinds = {s["status"] for s in sources}
        state = "missing" if not kinds else next(iter(kinds)) if len(kinds) == 1 else "conflicting"
        states.append({"warehouse": names[key], "status": state, "evidence": sources})
    covered = [s["warehouse"] for s in states if s["status"] in ("export_received", "zero_confirmed")]
    missing = [s["warehouse"] for s in states if s["status"] == "missing"]
    return {
        "expected": expected,
        "covered": covered,
        "missing": missing,
        "problems": problems,
        "warehouses": states,
        "mode": "warehouse and period",
        "complete": len(covered) == len(names) and not problems,
    }


def validate(tables, config):
    role, name = config["role"], config["table"]
    if "receipt_scope" in config:
        if role != "receipts":
            raise ValueError("Only receipt sources can declare receipt coverage.")
        config["receipt_scope"] = validate_scope(config["receipt_scope"])
    t = next((t for t in tables if t["name"] == name), None)
    if role not in REQUIRED or not t or t["hidden"] or not t["rows"]:
        raise ValueError("Choose an available table and record type.")
    start, end = config["header"], config["end"]
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(t["rows"])
    ):
        raise ValueError("Select a valid header and ending row.")
    if role != "reference" and (
        name in ("Pages", "Paragraphs") or t["rows"][start]["excluded"]
    ):
        raise ValueError("Choose a visible table header for reconciliation.")
    cols = config["columns"]
    if not isinstance(cols, dict) or any(
        k not in FIELDS
        or type(i) is not int
        or not 0 <= i < len(t["rows"][start]["values"])
        for k, i in cols.items()
    ):
        raise ValueError("Column mapping is invalid.")
    if len(set(cols.values())) != len(cols) or not all(
        k in cols for k in REQUIRED[role]
    ):
        raise ValueError("Map every required field to a distinct column.")
    if "receipt_scope" in config and "warehouse" in cols:
        names = {w.casefold() for w in config["receipt_scope"]["warehouses"]}
        idx = cols["warehouse"]
        for row in t["rows"][start + 1 : end]:
            if row["excluded"] in ("Subtotal or total label", "Hidden row"):
                continue
            if (
                idx >= len(row["values"])
                or row["values"][idx].strip().casefold() not in names
            ):
                raise ValueError(
                    "A selected receiving row has a missing or out-of-scope warehouse."
                )


def quantity(f):
    def number(value):
        if not re.fullmatch(r"\d{1,12}(?:\.\d{1,4})?", value):
            raise ValueError("Quantity or pack size is missing or invalid")
        return Decimal(value)

    q = number(f["quantity"])
    unit = f["unit"].lower()
    if unit in {"unit", "units", "each", "ea"}:
        return q
    if unit in {"case", "cases", "pack", "packs"}:
        if not f["pack"]:
            raise ValueError("Pack size required")
        p = number(f["pack"])
        if p <= 0:
            raise ValueError("Pack size must be positive")
        return q * p
    raise ValueError("Unknown unit")


def report(sources, rules, expected=None):
    with localcontext() as context:
        context.prec = 48
        return _report(sources, rules, expected)


def _report(sources, rules, expected):
    issues, records = [], []
    covered = {s["config"]["role"] for s in sources}
    for s in sources:
        c = s["config"]
        if c["role"] == "reference":
            continue
        t = next(t for t in s["tables"] if t["name"] == c["table"])
        for r in t["rows"][c["header"] + 1 : c["end"]]:
            f = {
                k: (
                    r["values"][i].strip()
                    if (i := c["columns"].get(k)) is not None and i < len(r["values"])
                    else ""
                )
                for k in FIELDS
            }
            ev = {
                "source": s["name"],
                "source_id": s["id"],
                "original_row": r["values"],
                "owner": s["owner"],
                "version": s["version"],
                "refreshed": s["refreshed"],
                "source_modified": c.get("modified"),
                "table": t["name"],
                "location": r["location"],
                "fields": f,
                "formulas": r["formulas"],
            }
            if r["excluded"] in ("Subtotal or total label", "Hidden row"):
                issues.append({"reason": r["excluded"], "evidence": [ev]})
                continue
            role = c["role"]
            error = r["excluded"]
            if role == "sales" and f["kind"].lower() not in ("sale", "customer return"):
                error = error or "Unknown sales event kind"
            if role == "receipts" and f["kind"].lower() not in (
                "",
                "receipt",
                "supplier return",
            ):
                error = error or "Unknown receipt event kind"
            if any(not f[k] for k in REQUIRED[role]):
                error = error or "Required value missing"
            try:
                q = quantity(f)
            except ValueError as exc:
                error, q = error or str(exc), None
            key = (f["supplier"], f["po"], f["line"])
            mapping = rules.get((f["supplier"], f["sku"])) if role != "orders" else None
            sku = mapping["sku"] if mapping else f["sku"]
            if mapping:
                ev["alias_confirmation"] = mapping
            ev["conversion"] = (
                f"{f['quantity']} × {f['pack'] or '?'}"
                if f["unit"].lower() in ("case", "cases", "pack", "packs")
                else f["quantity"]
            )
            records.append(
                {
                    "key": key,
                    "sku": sku,
                    "role": role,
                    "f": f,
                    "q": q,
                    "error": error,
                    "ev": ev,
                }
            )
    canonical = {
        (r["f"]["supplier"], r["sku"]) for r in records if r["role"] == "orders"
    }
    for rec in records:
        if (
            "alias_confirmation" in rec["ev"]
            and (rec["f"]["supplier"], rec["f"]["sku"]) in canonical
        ):
            rec["sku"] = rec["f"]["sku"]
            del rec["ev"]["alias_confirmation"]
    groups = defaultdict(list)
    for rec in records:
        f = rec["f"]
        key = rec["key"] if rec["role"] == "orders" else (f["supplier"], f["event"])
        groups[(rec["role"], key)].append(rec)
    receipts = [s for s in sources if s["config"]["role"] == "receipts"]
    coverage = receipt_coverage(receipts, expected)
    rows, events = {}, []
    for (role, key), members in groups.items():
        r = members[0]
        evidence = [m["ev"] for m in members]
        # Distinct evidence may corroborate an event only when every accounting dimension agrees.
        identities = {
            (
                m["key"],
                m["sku"],
                m["q"],
                m["error"],
                m["f"]["kind"].lower(),
                m["f"]["warehouse"],
                m["f"]["quantity"],
                m["f"]["unit"].lower(),
                m["f"]["pack"],
            )
            for m in members
        }
        error = (
            "Conflicting records for the same identifier"
            if len(identities) > 1
            else r["error"]
        )
        if error:
            issues.append({"reason": error, "evidence": evidence})
        if role == "orders":
            rows[key] = {
                "supplier": key[0],
                "po": key[1],
                "line": key[2],
                "sku": r["sku"],
                "description": r["f"]["description"],
                "ordered": None if error else r["q"],
                "received": Decimal(0) if "receipts" in covered else None,
                "evidence": evidence,
            }
        elif error:
            events.extend((m, [m["ev"]], True) for m in members)
        else:
            events.append((r, evidence, False))
    sales = {}
    for r, evidence, invalid in events:
        f = r["f"]
        if r["role"] == "sales":
            bucket = sales.setdefault(
                (f["supplier"], r["sku"]),
                {"sold": Decimal(0), "returned": Decimal(0), "evidence": []},
            )
            kind = "returned" if f["kind"].lower() == "customer return" else "sold"
            if invalid:
                bucket[kind] = None
                if f["kind"].lower() not in ("sale", "customer return"):
                    bucket["returned"] = bucket["sold"] = None
            elif bucket[kind] is not None:
                bucket[kind] += r["q"]
            bucket["evidence"].extend(evidence)
            continue
        row = rows.get(r["key"])
        if row is None:
            issues.append({"reason": "No matching PO line", "evidence": evidence})
            continue
        if row["sku"] != r["sku"]:
            issues.append(
                {
                    "reason": "Confirm supplier SKU alias",
                    "supplier": f["supplier"],
                    "alias": f["sku"],
                    "sku": row["sku"],
                    "evidence": evidence,
                }
            )
            invalid = True
        if invalid:
            row["received"] = None
        elif row["received"] is not None:
            sign = -1 if f["kind"].lower() == "supplier return" else 1
            row["received"] += sign * r["q"]
        row["evidence"].extend(evidence)
    for row in rows.values():
        row["outstanding"] = (
            None
            if row["ordered"] is None or row["received"] is None
            else row["ordered"] - row["received"]
        )
        row["observed_received"] = row["received"]
        if not coverage["complete"]:
            row["outstanding"] = None
            if row["received"] == 0:
                row["received"] = None
        b = row["outstanding"]
        row["status"] = (
            "Review"
            if b is None
            else "Short"
            if b > 0
            else "Over"
            if b < 0
            else "Complete"
        )
    totals = {}
    for row in rows.values():
        key = (row["supplier"], row["sku"])
        group = totals.setdefault(
            key,
            {
                "ordered": Decimal(0),
                "received": Decimal(0),
                "outstanding": Decimal(0),
                "evidence": [],
            },
        )
        for k in ("ordered", "received", "outstanding"):
            group[k] = None if group[k] is None or row[k] is None else group[k] + row[k]
        group["evidence"].extend(row["evidence"])
    for key in totals.keys() | sales.keys():
        group = totals.setdefault(
            key,
            {"ordered": None, "received": None, "outstanding": None, "evidence": []},
        )
        activity = sales.get(key, {})
        group.update(
            supplier=key[0],
            sku=key[1],
            sold=activity.get("sold"),
            returned=activity.get("returned"),
        )
        group["evidence"].extend(activity.get("evidence", []))
    return {
        "version": VERSION,
        "by_sku": sorted(totals.values(), key=lambda g: (g["supplier"], g["sku"])),
        "lines": list(rows.values()),
        "sales": [dict(supplier=k[0], sku=k[1], **v) for k, v in sales.items()],
        "issues": issues,
        "coverage": sorted(covered),
        "receipt_coverage": coverage,
        "sources": [
            {
                k: s[k]
                for k in (
                    "id",
                    "owner",
                    "name",
                    "version",
                    "refreshed",
                    "warning",
                    "config",
                )
            }
            for s in sources
        ],
        "definition": "Outstanding = ordered units − net warehouse receipts. Supplier returns reduce receipts. Sales and customer returns are shown separately by supplier and SKU. All selected rows and dates in the listed source versions are included.",
    }

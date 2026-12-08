"""Exact grouping over selected source rows and literal-cell spreadsheet exports."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation, localcontext
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell


def pivot(table, config, group, column, measure, query):
    header = table["rows"][config["header"]]["values"]
    for index in (group, column, measure):
        if index is not None and (
            type(index) is not int or not 0 <= index < len(header)
        ):
            raise ValueError("Select an available grouping or measure column.")
    groups = defaultdict(list)
    for row in table["rows"][config["header"] + 1 : config["end"]]:
        values = row["values"]
        if row["excluded"] or query.casefold() not in " ".join(values).casefold():
            continue

        def value(index, values=values):
            return values[index] if index is not None and index < len(values) else ""

        groups[value(group), value(column)].append((value(measure), row["location"]))
    result = []
    for (g, c), items in sorted(groups.items()):
        total = None
        if measure is not None:
            try:
                with localcontext() as ctx:
                    ctx.prec = 60
                    numbers = [Decimal(s.strip()) for s, _ in items]
                    if any(
                        not n.is_finite()
                        or abs(n.adjusted()) > 20
                        or len(n.as_tuple().digits) > 26
                        for n in numbers
                    ):
                        raise InvalidOperation()
                    total = str(sum(numbers))
            except InvalidOperation:
                pass
        result.append(
            {
                "group": g,
                "column": c,
                "count": len(items),
                "total": total,
                "locations": [p for _, p in items],
            }
        )
    return result


def export_book(report):
    wb = Workbook(write_only=True)

    def sheet(name, headers, rows):
        s = wb.create_sheet(name)
        s.freeze_panes = "A2"
        for row in [headers, *rows]:
            cells = []
            for val in row:
                if val is None:
                    val = "Unknown"
                cell = WriteOnlyCell(s, value=val)
                if isinstance(val, str):
                    cell.data_type = "s"
                cells.append(cell)
            s.append(cells)

    sku_keys = [
        "supplier",
        "sku",
        "ordered",
        "received",
        "sold",
        "returned",
        "outstanding",
    ]
    def receipt_headers(keys):
        if report["receipt_coverage"]["complete"]:
            return keys
        return ["observed_received" if key == "received" else key for key in keys]

    sheet("SKU summary", receipt_headers(sku_keys), [[r[k] for k in sku_keys] for r in report["by_sku"]])
    keys = [
        "supplier",
        "po",
        "line",
        "sku",
        "ordered",
        "received",
        "outstanding",
        "status",
    ]
    sheet("Purchase orders", receipt_headers(keys), [[r[k] for k in keys] for r in report["lines"]])
    keys = ["supplier", "sku", "sold", "returned"]
    sheet("Sales", keys, [[r[k] for k in keys] for r in report["sales"]])
    refs = {}
    for item in report["lines"] + report["sales"] + report["issues"]:
        for e in item["evidence"]:
            refs[e["source_id"], e["version"], e["table"], e["location"]] = e
    sheet(
        "Evidence",
        [
            "Source ID",
            "Source",
            "Version",
            "Table",
            "Location",
            "Imported UTC",
            "File modified",
            "Supplier",
            "PO",
            "Line",
            "SKU",
            "Event",
            "Raw quantity",
            "Unit",
            "Conversion",
        ],
        [
            [
                e["source_id"],
                e["source"],
                e["version"],
                e["table"],
                e["location"],
                e["refreshed"],
                e["source_modified"],
                *[
                    e["fields"][k]
                    for k in (
                        "supplier",
                        "po",
                        "line",
                        "sku",
                        "event",
                        "quantity",
                        "unit",
                    )
                ],
                e["conversion"],
            ]
            for e in refs.values()
        ],
    )
    sheet(
        "Exceptions",
        ["Reason", "Source", "Table", "Location"],
        [
            [i["reason"], e["source"], e["table"], e["location"]]
            for i in report["issues"]
            for e in i["evidence"]
        ],
    )
    sheet(
        "Definition",
        ["Rule version", "Generated UTC", "Definition"],
        [[report["version"], report["generated"], report["definition"]]],
    )
    sheet(
        "Coverage",
        [
            "Source",
            "Version",
            "Imported UTC",
            "Role",
            "Table",
            "Scope",
            "Freshness warning",
            "Receipt start",
            "Receipt end",
            "Declared warehouses",
        ],
        [
            [
                s["name"],
                s["version"],
                s["refreshed"],
                s["config"]["role"],
                s["config"]["table"],
                s["config"].get("coverage"),
                s["warning"],
                s["config"].get("receipt_scope", {}).get("start", ""),
                s["config"].get("receipt_scope", {}).get("end", ""),
                ", ".join(s["config"].get("receipt_scope", {}).get("warehouses", [])),
            ]
            for s in report["sources"]
        ],
    )
    coverage = report["receipt_coverage"]
    scope = coverage["expected"] or {}
    sheet(
        "Receipt coverage",
        [
            "Mode",
            "Start",
            "End",
            "Expected warehouses",
            "Covered",
            "Missing",
            "Complete",
            "Source issues",
        ],
        [
            [
                coverage["mode"],
                scope.get("start", ""),
                scope.get("end", ""),
                ", ".join(scope.get("warehouses", [])),
                ", ".join(coverage["covered"]),
                ", ".join(coverage["missing"]),
                coverage["complete"],
                "\n".join(
                    p["source"] + " · " + p["reason"] for p in coverage["problems"]
                ),
            ]
        ],
    )
    sheet(
        "Warehouse evidence",
        ["Warehouse", "Status", "Receipt source", "Source version", "Source status"],
        [
            [w["warehouse"], w["status"], s.get("source"), s.get("version"), s.get("status")]
            for w in coverage.get("warehouses", [])
            for s in w["evidence"] or [{}]
        ],
    )
    out = BytesIO()
    wb.save(out)
    return out.getvalue()

"""Deterministic, bounded reference copies from explicitly owned source revisions."""
import hashlib
import hmac
import io
import json
import re
import secrets
from datetime import datetime

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

import store
from extract import extract, MAX_GENERATED_FILE as MAX_FILE

MAX_ROWS = 5000
MAX_COLUMNS = 64
MAX_CELLS = 50000
MAX_TEXT = 2 * 1024 * 1024
KEY = secrets.token_bytes(32)
FORMATS = {"%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"}
TOTALS = {"total", "subtotal", "grand total"}


def source_table(db, who, sid, version):
    if type(sid) is not int or not 1 <= sid < 2**63:
        raise ValueError("Choose an imported file.")
    rows = store.visible(db, who, sid)
    if not rows or (rows[0]["tenant"], rows[0]["owner"]) != who:
        raise PermissionError()
    source = rows[0]
    if version != source["head"] or source["warning"]:
        raise ValueError("Source changed or needs attention. Reopen this studio.")
    config = json.loads(source["config"])
    table = next((t for t in json.loads(source["tables"]) if t["name"] == config["table"]), None)
    if not table or table["hidden"] or table["name"] in {"Pages", "Paragraphs"}:
        raise ValueError("Select a visible structured data table.")
    selected = table["rows"][config["header"]:config["end"]]
    if len(selected) < 2 or len(selected) > MAX_ROWS + 1:
        raise ValueError("Select 1 to 5,000 data rows and their header.")
    headers = selected[0]["values"]
    if not 1 <= len(headers) <= MAX_COLUMNS:
        raise ValueError("Use a table of at most 64 columns.")
    headers = validate_headers(headers)
    values = []
    for row in selected:
        if row["excluded"] or row["formulas"]:
            raise ValueError("Selected rows contain excluded content or formulas. Select a plain value-only table.")
        if len(row["values"]) > len(headers):
            raise ValueError("A row has more values than the header. Fix the source layout.")
        values.append(row["values"] + [""] * (len(headers) - len(row["values"])))
    checked(headers, values[1:])
    return headers, values[1:], {"source": sid, "version": source["head"], "table": table["name"]}


def describe(db, who, body):
    headers, rows, provenance = source_table(db, who, body.get("source"), body.get("version"))
    return {"headers": headers, "row_count": len(rows), **provenance}


def validate_headers(headers):
    if any(not isinstance(v, str) or not v.strip() or len(v) > 120
           or not v.isprintable() for v in headers):
        raise ValueError("Headers must be nonempty printable names, up to 120 characters.")
    if len({v.strip().casefold() for v in headers}) != len(headers):
        raise ValueError("Column names must be unique, ignoring case and outer spaces.")
    return list(headers)


def checked(headers, rows, *, max_rows=MAX_ROWS):
    if not rows:
        raise ValueError("At least one nonempty data row is required.")
    if len(rows) > max_rows or len(headers) > MAX_COLUMNS or (len(rows) + 1) * len(headers) > MAX_CELLS:
        raise ValueError(f"Selected data exceeds the {max_rows:,}-row, 64-column or 50,000-cell limit.")
    chars = 0
    for row in [headers, *rows]:
        if len(row) != len(headers) or not any(row):
            raise ValueError("A transformation would produce a completely blank or irregular row.")
        for value in row:
            if (not isinstance(value, str) or len(value) > 8192 or ILLEGAL_CHARACTERS_RE.search(value)
                    or re.search(r"[\ud800-\udfff\ufffe\uffff]", value)):
                raise ValueError("Values must be Excel-compatible text, at most 8,192 characters.")
            if value.strip().casefold() in TOTALS:
                raise ValueError("Subtotal or total labels are not ordinary data rows.")
            chars += len(value.encode("utf-8"))
            if chars > MAX_TEXT:
                raise ValueError("Transformation exceeds the 2 MiB text limit.")


def column(op, headers):
    value = op.get("column")
    if type(value) is not int or not 0 <= value < len(headers):
        raise ValueError("Choose an available column for this transformation.")
    return value


def iso_date(value, fmt):
    if value == "":
        return value
    try:
        parsed = datetime.strptime(value, fmt)
        if parsed.strftime(fmt) != value:
            raise ValueError()
        if fmt != "%Y-%m-%d":
            other = "%d/%m/%Y" if fmt == "%m/%d/%Y" else "%m/%d/%Y"
            try:
                alternative = datetime.strptime(value, other)
            except ValueError:
                alternative = parsed
            if alternative != parsed:
                raise ValueError()
        return parsed.date().isoformat()
    except ValueError:
        raise ValueError("A date does not exactly match the format or is ambiguous. Use unambiguous dates.") from None


def transform(db, who, body):
    name = body.get("name")
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,89}\.xlsx", name)
            or re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])", name[:-5].strip())):
        raise ValueError("Choose a simple new .xlsx filename, using letters, numbers, spaces, hyphens or underscores.")
    # Case-insensitive collision check also protects ordinary Windows downloads.
    if any(row["name"].casefold() == name.casefold() for row in db.execute(
            "SELECT name FROM sources WHERE tenant=? AND owner=?", who)):
        raise ValueError("That filename already exists. Choose another name.")
    headers, rows, info = source_table(db, who, body.get("source"), body.get("version"))
    sources = [info]
    append = body.get("append")
    if append is not None:
        if not isinstance(append, dict) or set(append) != {"source", "version"} or append["source"] == info["source"]:
            raise ValueError("Choose a different compatible owned file to append.")
        other_headers, other_rows, other_info = source_table(db, who, append["source"], append["version"])
        if other_headers != headers:
            raise ValueError("Append requires the exact same column names and order.")
        rows += other_rows
        sources.append(other_info)
    checked(headers, rows)
    input_count = len(rows)
    steps = body.get("operations")
    if not isinstance(steps, list) or len(steps) > 8 or (not steps and not append):
        raise ValueError("Choose one to eight transformations, or append a compatible file.")
    removed = changed = 0
    for op in steps:
        if not isinstance(op, dict):
            raise ValueError("Choose an available transformation.")
        kind = op.get("kind")
        if kind == "deduplicate" and set(op) == {"kind"}:
            unique = {}
            for row in rows:
                unique.setdefault(tuple(row), row)
            removed += len(rows) - len(unique)
            rows = list(unique.values())
        elif kind == "trim" and set(op) == {"kind", "column"}:
            i = column(op, headers)
            for row in rows:
                result = row[i].strip()
                changed += result != row[i]
                row[i] = result
        elif kind == "normalize_date" and set(op) == {"kind", "column", "format"}:
            i = column(op, headers)
            fmt = op["format"]
            if not isinstance(fmt, str) or fmt not in FORMATS:
                raise ValueError("Choose a supported date format.")
            for row in rows:
                result = iso_date(row[i], fmt)
                changed += result != row[i]
                row[i] = result
        elif kind == "split" and set(op) == {"kind", "column", "delimiter", "left", "right"}:
            i = column(op, headers)
            sep = op["delimiter"]
            if not isinstance(sep, str) or not sep or len(sep) > 16 or not sep.isprintable():
                raise ValueError("Enter a visible delimiter of 1 to 16 characters.")
            headers = validate_headers(headers + [op["left"], op["right"]])
            for row in rows:
                if row[i] == "":
                    row.extend(["", ""])
                    continue
                if row[i].count(sep) != 1:
                    raise ValueError("Each nonempty selected value must contain the delimiter exactly once.")
                row.extend(row[i].split(sep))
                changed += 1
        else:
            raise ValueError("Unknown transformation or unexpected settings.")
        checked(headers, rows)
    provenance = {"sources": sources, "operations": steps, "input_rows": input_count,
                  "output_rows": len(rows), "duplicates_removed": removed}
    encoded = json.dumps([list(who), name, provenance, headers, rows], ensure_ascii=True,
                         sort_keys=True, separators=(",", ":")).encode()
    receipt = hmac.new(KEY, encoded, hashlib.sha256).hexdigest()
    return {"headers": headers, "rows": rows, "provenance": provenance, "receipt": receipt,
            "changed_values": changed, "name": name}


def preview(db, who, body):
    if set(body) - {"source", "version", "name", "operations", "append"}:
        raise ValueError("Unknown transformation request fields.")
    review = transform(db, who, body)
    return {"headers": review["headers"], "sample": review["rows"][:12], "receipt": review["receipt"],
            "changed_values": review["changed_values"], "name": review["name"],
            **review["provenance"]}


def save(db, who, body):
    if set(body) - {"source", "version", "name", "operations", "append", "receipt", "confirm"}:
        raise ValueError("Unknown transformation request fields.")
    if body.get("confirm") is not True:
        raise ValueError("Review and confirm the new dataset first.")
    review = transform(db, who, body)
    receipt = body.get("receipt")
    if (not isinstance(receipt, str) or len(receipt) != 64 or not receipt.isascii()
            or not hmac.compare_digest(receipt, review["receipt"])):
        raise ValueError("Preview no longer matches. Preview again before saving.")
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Transformed")
    provenance = review["provenance"]
    book.properties.description = json.dumps(provenance, ensure_ascii=True)
    for row in [review["headers"], *review["rows"]]:
        cells = []
        for value in row:
            cell = WriteOnlyCell(sheet, value=value)
            cell.data_type = "s"
            cell.number_format = "@"
            cells.append(cell)
        sheet.append(cells)
    stream = io.BytesIO()
    book.save(stream)
    book.close()
    data = stream.getvalue()
    if len(data) > MAX_FILE:
        raise ValueError("The generated workbook exceeds 5 MiB.")
    # Only locally generated literal workbook bytes are parsed, not arbitrary uploads.
    tables = extract(review["name"], data)
    if len(tables) != 1 or tables[0]["hidden"] or any(r["formulas"] or r["excluded"] for r in tables[0]["rows"]):
        raise ValueError("The generated workbook did not pass the literal-data verification.")
    if [r["values"] for r in tables[0]["rows"]] != [review["headers"], *review["rows"]]:
        raise ValueError("The generated workbook did not preserve the reviewed values.")
    config = {"role": "reference", "table": "Transformed", "header": 0,
              "end": len(tables[0]["rows"]), "columns": {},
              "coverage": "Derived Reference copy; XLSX document properties retain the input revisions and recipe.",
              "transform_provenance": provenance}
    version = store.publish(db, who, review["name"], data, tables, config, None)
    sid = store.head(db, who, review["name"])["id"]
    store.audit(db, who, "save-transformed-reference", sid)
    return {"source_id": sid, "version": version, "name": review["name"],
            "output_rows": provenance["output_rows"]}

"""Bounded portable-file extraction. Worker reads bytes on stdin and emits JSON."""

import csv
import io
import json
import os
import re
import sys
import stat
import zipfile
from pathlib import Path

from defusedxml.ElementTree import fromstring, iterparse

MAX_FILE = 10 * 1024 * 1024
MAX_GENERATED_FILE = 5 * 1024 * 1024  # unchanged export/SQL snapshot cap
MAX_EXPANDED = 24 * 1024 * 1024
MAX_ROWS = 12000
MAX_COLS = 128
MAX_CELLS = 160000


def table(name, entries, hidden=False):
    rows = []
    for location, values, formulas, excluded in entries:
        if len(values) > MAX_COLS or len(rows) >= MAX_ROWS:
            raise ValueError("Table exceeds the supported dimensions.")
        if not any(v != "" for v in values) and not formulas:
            continue
        if any(len(v) > 32000 for v in values):
            raise ValueError("A cell exceeds the 32,000 character limit.")
        if any(
            v.strip().lower() in {"total", "subtotal", "grand total"} for v in values
        ) or any("SUBTOTAL(" in f.upper() for f in formulas.values()):
            excluded = excluded or "Subtotal or total label"
        rows.append(
            {
                "location": location,
                "values": values,
                "formulas": formulas,
                "excluded": excluded,
            }
        )
    return {"name": name, "rows": rows, "hidden": hidden}


def check_office_archive(archive):
    """Reject ambiguous archive structure and active content before Office parsing."""
    parts = archive.infolist()
    if len(parts) > 1500 or sum(p.file_size for p in parts) > MAX_EXPANDED:
        raise ValueError("Expanded document exceeds the import limit.")
    seen = set()
    nodes = 0
    for p in parts:
        name = p.filename
        normalized = name.rstrip("/")
        pieces = normalized.split("/")
        folded = normalized.casefold()
        if (p.orig_filename != name or not normalized or len(name) > 300
                or any(not x or x in {".", ".."} for x in pieces)
                or any(c in name for c in ("\\", ":"))
                or any(ord(c) < 32 or ord(c) == 127 for c in name)
                or folded in seen
                or stat.S_ISLNK(p.external_attr >> 16)):
            raise ValueError("Office archive contains unsupported or ambiguous entries.")
        seen.add(folded)
        if (p.flag_bits & 1 or "vbaproject" in folded
                or any(c in {"activex", "embeddings", "macrosheets"} for c in folded.split("/"))
                or folded.endswith((".exe", ".dll", ".vbs", ".js", ".hta", ".ps1", ".bat", ".cmd"))):
            raise ValueError("Office archive contains encrypted or active content.")
        if p.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise ValueError("Office archive uses unsupported compression.")
        if p.is_dir():
            continue
        with archive.open(p) as part:
            if folded.endswith((".xml", ".rels")):
                # Validate all XML before delegating to third-party readers.
                # Count only end events, clear elements, and disallow DTDs/entities.
                for _, elem in iterparse(part, forbid_dtd=True, forbid_entities=True, forbid_external=True):
                    nodes += 1
                    if folded == "[content_types].xml" or folded.endswith(".rels"):
                        content = (elem.get("ContentType", "") + " " + elem.get("Type", "")).casefold()
                        if any(marker in content for marker in ("macroenabled", "vbaproject", "activex", "oleobject", "macrosheet")):
                            raise ValueError("Office archive contains encrypted or active content.")
                    if nodes > 600_000:
                        raise ValueError("Office archive exceeds the XML complexity limit.")
                    elem.clear()
            else:
                while part.read(64 * 1024):
                    pass


def workbook(data, archive):
    import openpyxl
    from openpyxl.utils import coordinate_to_tuple, get_column_letter

    cells = 0
    for name in archive.namelist():
        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
            with archive.open(name) as part:
                for _, elem in iterparse(part):
                    if elem.tag.endswith("}c"):
                        row, col = coordinate_to_tuple(elem.attrib["r"])
                        cells += 1
                        if row > MAX_ROWS or col > MAX_COLS or cells > MAX_CELLS:
                            raise ValueError("Workbook exceeds supported cell limits.")
                    elem.clear()
    books = [
        openpyxl.load_workbook(io.BytesIO(data), data_only=flag, keep_links=False)
        for flag in (False, True)
    ]
    result = []
    for ws in books[0].worksheets:
        cached = books[1][ws.title]
        if ws.max_column * ws.max_row > MAX_CELLS:
            raise ValueError(
                "Selected worksheet exceeds the supported rectangular range."
            )

        def entries(ws=ws, cached=cached):
            for row in ws.iter_rows():
                values, formulas = [], {}
                exclusion = "Hidden row" if ws.row_dimensions[row[0].row].hidden else ""
                for cell in row:
                    v = cell.value
                    if cell.data_type == "f":
                        formulas[str(len(values))] = str(v)
                        cache = cached[cell.coordinate]
                        v = cache.value
                        if v is None or cache.data_type == "e":
                            exclusion = "Formula result unavailable"
                    if cell.data_type == "e":
                        exclusion = "Spreadsheet error"
                    if isinstance(v, int) and re.fullmatch(
                        r"0{2,32}", cell.number_format or ""
                    ):
                        v = str(v).zfill(len(cell.number_format))
                    values.append("" if v is None else str(v))
                n = row[0].row
                yield (
                    f"A{n}:{get_column_letter(len(row))}{n}",
                    values,
                    formulas,
                    exclusion,
                )

        result.append(table(ws.title, entries(), ws.sheet_state != "visible"))
    return result


def document(archive):
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body = fromstring(archive.read("word/document.xml")).find(ns + "body")
    tables, paragraphs = [], []
    for i, part in enumerate(body, 1):
        if part.tag == ns + "p":
            paragraphs.append((f"Paragraph {i}", ["".join(part.itertext())], {}, ""))
        elif part.tag == ns + "tbl":
            rows = []
            for j, row in enumerate(part.findall(ns + "tr"), 1):
                values = [
                    "\n".join(
                        "".join(t.text or "" for t in p.iter(ns + "t"))
                        for p in cell.findall(ns + "p")
                    )
                    for cell in row.findall(ns + "tc")
                ]
                rows.append((f"Table {i}, row {j}", values, {}, ""))
            tables.append(table(f"Table {i}", rows))
    if paragraphs:
        tables.append(table("Paragraphs", [("Header", ["Text"], {}, "")] + paragraphs))
    return tables


def record_table(records):
    """Produce one flat table. Preserve record locations and first-seen key order."""
    fields, canonical, rows = [], {}, []
    for n, record in enumerate(records, 1):
        if n >= MAX_ROWS:
            raise ValueError("File exceeds the row limit.")
        if not isinstance(record, dict) or not record or not any(record.values()):
            raise ValueError("Structured records must be nonempty objects with scalar values.")
        for key in record:
            folded = key.strip().casefold()
            if not folded or len(key) > 128:
                raise ValueError("Structured records need field names of 1 to 128 characters.")
            if folded in canonical and canonical[folded] != key:
                raise ValueError("Structured records contain ambiguous field names.")
            if folded not in canonical:
                fields.append(key)
                canonical[folded] = key
                if len(fields) > MAX_COLS:
                    raise ValueError("Table exceeds the supported dimensions.")
        if len(fields) * (n + 1) > MAX_CELLS:
            raise ValueError("File exceeds the cell limit.")
        rows.append(record)
    if not rows:
        raise ValueError("No readable records.")
    result = table("Records", [
        (f"Record {n}", [row.get(key, "") for key in fields], {}, "")
        for n, row in enumerate(rows, 1)
    ])
    result["rows"].insert(0, {
        "location": "Header", "values": fields, "formulas": {}, "excluded": "",
    })
    return result


def scalar_json_records(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Structured records contain a duplicate field.")
            result[key] = value
        return result

    def nonfinite(_):
        raise ValueError("Structured records do not support non-finite numbers.")

    try:
        # Use the exact numeric text, never an intermediate binary float.
        raw = json.loads(data.decode("utf-8-sig"), object_pairs_hook=pairs,
                         parse_int=str, parse_float=str, parse_constant=nonfinite)
    except RecursionError as exc:
        raise ValueError("Structured records do not support nested values.") from exc
    if not isinstance(raw, list):
        raise ValueError("Structured records require a JSON array of flat objects.")
    for obj in raw:
        if not isinstance(obj, dict):
            raise ValueError("Structured records require a JSON array of flat objects.")
        result = {}
        for key, value in obj.items():
            if value is None:
                result[key] = ""
            elif isinstance(value, bool):
                result[key] = "true" if value else "false"
            elif isinstance(value, str):
                result[key] = value
            else:
                raise ValueError("Structured records do not support nested values.")
        yield result


def scalar_xml_records(data):
    root = fromstring(data, forbid_dtd=True)
    if root.tag != "records" or root.attrib or (root.text or "").strip():
        raise ValueError("Structured records require an XML records root with no attributes.")
    for entry in root:
        if (entry.tag != "record" or entry.attrib or (entry.text or "").strip()
                or (entry.tail or "").strip()):
            raise ValueError("Structured records require flat XML record elements.")
        result = {}
        for field in entry:
            if (not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", field.tag)
                    or len(field) or field.attrib or (field.tail or "").strip()):
                raise ValueError("Structured records require plain scalar XML fields.")
            if field.tag in result:
                raise ValueError("Structured records contain a duplicate field.")
            result[field.tag] = field.text or ""
        yield result


def extract(name, data):
    if not 0 < len(data) <= MAX_FILE:
        raise ValueError("Select a nonempty file up to 10 MiB.")
    ext = Path(name).suffix.lower()
    if ext in (".csv", ".tsv"):
        stream = io.StringIO(data.decode("utf-8-sig"), newline="")
        reader = csv.reader(
            stream, delimiter="\t" if ext == ".tsv" else ",", strict=True
        )
        rows = []
        for vals in reader:
            if len(rows) >= MAX_ROWS:
                raise ValueError("File exceeds the row limit.")
            rows.append((f"Row {reader.line_num}", vals, {}, ""))
        result = [table("Records", rows)]
    elif ext in (".json", ".xml"):
        records = scalar_json_records(data) if ext == ".json" else scalar_xml_records(data)
        result = [record_table(records)]
    elif ext in (".xlsx", ".docx"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            check_office_archive(archive)
            result = workbook(data, archive) if ext == ".xlsx" else document(archive)
    elif ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted or len(reader.pages) > 200:
            raise ValueError("Select an unencrypted PDF of at most 200 pages.")
        rows = [("Header", ["Text"], {}, "")]
        for i, page in enumerate(reader.pages, 1):
            rows.append(
                (
                    f"Page {i}",
                    [page.extract_text() or "[No extractable text]"],
                    {},
                    "Evidence only",
                )
            )
        result = [table("Pages", rows)]
    else:
        raise ValueError("Supported files are CSV, TSV, JSON, XML, XLSX, DOCX and text PDF.")
    if not any(t["rows"] for t in result):
        raise ValueError("No readable records.")
    if sum(len(r["values"]) for t in result for r in t["rows"]) > MAX_CELLS:
        raise ValueError("File exceeds the cell limit.")
    return result


if __name__ == "__main__":
    try:
        if os.name == "posix":
            import resource
            import signal

            signal.alarm(20)
            resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
            if sys.platform.startswith("linux"):
                resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))

        # Deny network activity by Python parser dependencies.
        def no_network(event, args):
            if event.startswith("socket.") or event in (
                "subprocess.Popen",
                "os.system",
            ):
                raise PermissionError("Worker operation denied")

        sys.addaudithook(no_network)
        result = json.dumps(
            extract(sys.argv[1], sys.stdin.buffer.read(MAX_FILE + 1)), ensure_ascii=True
        )
        if len(result) > 20 << 20:
            raise ValueError("Extracted evidence exceeds the workspace limit.")
        sys.stdout.write(result)
    except Exception as exc:  # noqa: BLE001 - parser failures cross an untrusted boundary
        safe = (
            str(exc)
            if type(exc) is ValueError
            and exc.__traceback__.tb_next
            and str(exc).startswith(
                (
                    "Select ",
                    "Table ",
                    "A cell ",
                    "Workbook ",
                    "Selected ",
                    "Structured ",
                    "File exceeds",
                    "Expanded ",
                    "Office archive ",
                    "Encrypted ",
                    "Supported ",
                    "No readable",
                    "Extracted ",
                )
            )
            else "File could not be read. Check its format, encoding and protection."
        )
        sys.stdout.write(json.dumps({"error": safe}))
        sys.exit(2)

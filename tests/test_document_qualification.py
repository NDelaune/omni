"""Synthetic acceptance fixtures for selected DOCX/XLSX tables and PDF references."""

import base64
import io
import unittest
import zipfile
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.worksheet.pagebreak import Break
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import app
import test_workspace


ORDER_COLUMNS = ("supplier", "po", "line", "sku", "quantity", "unit", "pack")
RECEIPT_COLUMNS = ("supplier", "po", "line", "sku", "event", "quantity", "unit", "warehouse")


def supplier_word_order(literal_repeated_header=False):
    def row(values, properties="", merges=None):
        merges = merges or {}
        cells = "".join(
            f"<w:tc>{merges.get(i, '')}<w:p><w:r><w:t>{escape(value)}</w:t></w:r></w:p></w:tc>"
            for i, value in enumerate(values)
        )
        return f"<w:tr>{properties}{cells}</w:tr>"

    repeated = "<w:trPr><w:tblHeader/></w:trPr>"
    span = "<w:tcPr><w:gridSpan w:val='7'/></w:tcPr>"
    original = row(ORDER_COLUMNS, repeated) + row(
        ("Merewick", "PO-Q17", "10", "00042", "8", "case", "12")
    )
    current = (
        row(ORDER_COLUMNS, repeated)
        + row(("Merewick", "PO-Q17", "10", "00042", "10", "case", "12"))
        + (row(ORDER_COLUMNS) if literal_repeated_header else "")
        + row(("Total",), merges={0: span})
    )
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body>
<w:p><w:r><w:t>Superseded purchase order</w:t></w:r></w:p>
<w:tbl>{original}</w:tbl>
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
<w:p><w:r><w:t>Signed revision: replaces the prior table</w:t></w:r></w:p>
<w:tbl>{current}</w:tbl>
<w:sectPr/>
</w:body>
</w:document>"""
    types = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
    rels = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", xml)
    return out.getvalue()


def warehouse_receipt():
    wb = Workbook()
    ws = wb.active
    ws.title = "West receipts"
    ws.append(RECEIPT_COLUMNS)
    ws.append(("Merewick", "PO-Q17", "10", 42, "R-Q17-1", 48, "unit", "West"))
    ws.append(("Merewick", "PO-Q17", "10", 42, "R-Q17-2", 36, "unit", "West"))
    ws.append(("Merewick", "PO-Q17", "10", 42, "R-Q17-3", 12, "unit", "West"))
    for cell in ("D2", "D3", "D4"):
        ws[cell].number_format = "00000"
    ws.append(("Total", None, None, None, None, 96))
    ws.merge_cells("A5:E5")
    ws.print_title_rows = "1:1"
    ws.row_breaks.append(Break(id=3))
    out = io.BytesIO()
    wb.save(out)
    wb.close()
    return out.getvalue()


def incomplete_pdf():
    """A one-page file whose text self-identifies as page 1 of 2."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    display = DecodedStreamObject()
    display.set_data(b"BT /F1 14 Tf 40 720 Td (Page 1 of 2 - PO-Q17 - quantity 1? units) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(display)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class DocumentQualification(unittest.TestCase):
    setUp = test_workspace.Workspace.setUp
    call = test_workspace.Workspace.call

    @staticmethod
    def upload(name, data):
        return {"name": name, "data": base64.b64encode(data).decode()}

    def test_approved_word_revision_matches_excel_receipts_with_trace(self):
        po = self.upload("synthetic-po.docx", supplier_word_order())
        receiving = self.upload("synthetic-receipt.xlsx", warehouse_receipt())
        preview = self.call("preview", po)
        tables = {t["name"]: t for t in preview["tables"]}
        self.assertEqual(tables["Table 2"]["rows"][1]["values"][4], "8")
        revised = tables["Table 5"]
        self.assertEqual(revised["rows"][1]["values"][3:5], ["00042", "10"])
        self.assertEqual(revised["rows"][2]["excluded"], "Subtotal or total label")
        self.call("import", {
            **po, "base": preview["base"], "config": app.defaults(revised, "orders"),
        })

        scope = {"start": "2026-12-01", "end": "2026-12-31", "warehouses": ["West"]}
        self.call("close-scope", scope)
        preview = self.call("preview", receiving)
        receipt = preview["tables"][0]
        self.assertEqual(receipt["rows"][1]["values"][3], "00042")
        self.assertEqual(receipt["rows"][4]["excluded"], "Subtotal or total label")
        config = {**app.defaults(receipt, "receipts"), "receipt_scope": scope}
        self.call("import", {**receiving, "base": preview["base"], "config": config})

        report = self.call("export")
        self.assertEqual(len(report["lines"]), 1)
        self.assertTrue(report["receipt_coverage"]["complete"])
        line = report["lines"][0]
        self.assertEqual((line["po"], line["line"], line["sku"]), ("PO-Q17", "10", "00042"))
        self.assertEqual(
            (line["ordered"], line["received"], line["outstanding"]),
            ("120", "96", "24"),
        )
        self.assertEqual(
            [(e["source"], e["location"], e["fields"]["quantity"]) for e in line["evidence"]],
            [
                ("synthetic-po.docx", "Table 5, row 2", "10"),
                ("synthetic-receipt.xlsx", "A2:H2", "48"),
                ("synthetic-receipt.xlsx", "A3:H3", "36"),
                ("synthetic-receipt.xlsx", "A4:H4", "12"),
            ],
        )
        workspace = self.call("workspace")
        source = next(s for s in workspace["sources"] if s["name"] == po["name"])
        self.assertEqual(
            self.call(f"source/{source['id']}/original/{source['version']}"),
            base64.b64decode(po["data"]),
        )

    def test_literal_repeated_header_requires_review(self):
        po = self.upload("synthetic-repeated.docx", supplier_word_order(True))
        preview = self.call("preview", po)
        revised = next(t for t in preview["tables"] if t["name"] == "Table 5")
        self.assertEqual(revised["rows"][2]["location"], "Table 5, row 3")
        self.assertEqual(revised["rows"][2]["values"], list(ORDER_COLUMNS))
        self.assertFalse(revised["rows"][2]["excluded"])
        self.call("import", {
            **po, "base": preview["base"], "config": app.defaults(revised, "reference"),
        })
        self.assertEqual(self.call("export")["lines"], [])

    def test_quantity_on_incomplete_pdf_stays_reference_only(self):
        pdf = self.upload("synthetic-incomplete.pdf", incomplete_pdf())
        preview = self.call("preview", pdf)
        pages = preview["tables"][0]
        self.assertEqual([r["location"] for r in pages["rows"]], ["Header", "Page 1"])
        self.assertIn("Page 1 of 2", pages["rows"][1]["values"][0])
        self.assertIn("quantity 1?", pages["rows"][1]["values"][0])
        self.assertEqual(pages["rows"][1]["excluded"], "Evidence only")
        for role in ("orders", "receipts"):
            with self.subTest(role=role):
                failure = self.call("import", {
                    **pdf, "base": preview["base"], "config": app.defaults(pages, role),
                }, status=400)
                self.assertIn("visible table header", failure["error"])
        self.call("import", {
            **pdf, "base": preview["base"], "config": app.defaults(pages, "reference"),
        })
        self.assertEqual(self.call("export")["lines"], [])

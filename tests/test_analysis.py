import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import load_workbook

import app
import store
from analysis_tools import export_book, pivot
from engine import report
from extract import extract
from sql_snapshot import read_view


class Analysis(unittest.TestCase):
    def test_grouping_exactness_and_missing(self):
        t = extract("t.csv", b"group,value\nA,0.1\nA,0.2\nB,unknown\n")[0]
        rows = pivot(t, app.defaults(t, "reference"), 0, None, 1, "")
        self.assertEqual(rows[0]["total"], "0.3")
        self.assertEqual(rows[0]["locations"], ["Row 2", "Row 3"])
        self.assertIsNone(rows[1]["total"])

    def test_workbook_literal_cells(self):
        t = extract(
            "orders.csv",
            b"supplier,po,line,sku,quantity,unit\n=ACME,PO1,1,00042,10,each\n",
        )
        s = {
            "id": 1,
            "name": "orders.csv",
            "owner": "alice",
            "refreshed": store.now(),
            "warning": "",
            "version": "fixture",
            "tables": t,
            "config": app.defaults(t[0], "orders"),
        }
        r = report([s], {})
        r["generated"] = store.now()
        wb = load_workbook(io.BytesIO(export_book(r)))
        self.assertEqual(wb["Purchase orders"]["A2"].data_type, "s")
        self.assertEqual(wb["Purchase orders"]["A2"].value, "=ACME")
        self.assertEqual(wb["Purchase orders"]["D2"].value, "00042")
        self.assertEqual(wb["Evidence"]["E2"].value, "Row 2")
        self.assertEqual(wb["Purchase orders"]["G2"].value, "Unknown")

    def test_approved_view_with_record_keys(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "inventory.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(
                    "CREATE TABLE inventory(sku TEXT,quantity INT); INSERT INTO inventory VALUES ('00042',3); CREATE VIEW approved AS SELECT * FROM inventory;"
                )
            m = {
                "driver": "sqlite",
                "database": str(path),
                "view": "approved",
                "key": "sku",
            }
            raw, tables = read_view(m)
            self.assertIn(b"00042", raw)
            self.assertEqual(tables[0]["rows"][1]["location"], "approved.sku=00042")
            with self.assertRaises(ValueError):
                read_view({**m, "view": "inventory"})

    def test_supplier_return_and_conflict(self):
        header = b"supplier,po,line,sku,event,kind,quantity,unit\n"

        def source(i, role, raw):
            t = extract("r.csv", raw)
            return {
                "id": i,
                "owner": "owner",
                "name": role,
                "version": str(i),
                "refreshed": store.now(),
                "warning": "",
                "tables": t,
                "config": {**app.defaults(t[0], role), "complete": True},
            }

        order = source(1, "orders", header + b"S,P,1,001,,,20,each\n")
        receipt = (
            header
            + b"S,P,1,001,R1,receipt,18,each\nS,P,1,001,T1,supplier return,2,each\n"
        )
        r = report([order, source(2, "receipts", receipt)], {})
        self.assertEqual(r["lines"][0]["outstanding"], 4)
        r = report(
            [order, source(2, "receipts", receipt + b"S,P,1,001,R1,receipt,15,each\n")],
            {},
        )
        self.assertIsNone(r["lines"][0]["outstanding"])
        self.assertIn(
            "Conflicting records for the same identifier",
            [i["reason"] for i in r["issues"]],
        )

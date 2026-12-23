"""Database builder WSGI acceptance tests using fictional imported records only."""
import base64
import contextlib
import io
import sqlite3
import unittest
from unittest.mock import patch

import app
import database_export
import store
import test_workspace
from extract import extract


class DatabaseExport(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.call = self.fx.call

    def upload(self, name, data, old=None):
        raw = data.encode() if isinstance(data, str) else data
        config = app.defaults(extract(name, raw)[0], "reference")
        self.call("import", {"name": name, "data": base64.b64encode(raw).decode(),
                             "config": config, "base": None if old is None else old["version"]})
        return next(s for s in self.call("workspace")["sources"] if s["name"] == name)

    def table(self, source, name, columns, pk=None):
        return {"source_id": source["id"], "version": source["version"], "name": name,
                "columns": [{"index": index, "name": label, "type": kind}
                            for index, label, kind in columns], "primary_key": pk}

    def plan(self):
        products = self.upload("products.csv", "SKU,Name,Amount\n00042,Blue pen,3.25\n00043,Red pen,9.00\n")
        counts = self.upload("counts.csv", "Count ID,SKU,Quantity\n1,00042,12\n2,00043,0\n3,,8\n")
        tables = [self.table(products, "products", [(0, "sku", "TEXT"), (1, "name", "TEXT"),
                                                   (2, "amount", "TEXT")], "sku"),
                  self.table(counts, "counts", [(0, "count_id", "INTEGER"), (1, "sku", "TEXT"),
                                                 (2, "quantity", "INTEGER")], "count_id")]
        relationship = {"table": "counts", "column": "sku", "references_table": "products",
                        "references_column": "sku"}
        return products, counts, {"tables": tables, "relationships": [relationship]}

    def test_multitable_preview_download_and_enforced_relationships(self):
        products, _, plan = self.plan()
        desc = self.call("sql-export-describe", {"source_id": products["id"], "version": products["version"]})
        self.assertEqual(desc["columns"][0], {"index": 0, "name": "SKU", "header": "SKU", "type": "TEXT"})
        preview = self.call("sql-export-preview", plan)
        self.assertEqual([t["row_count"] for t in preview["tables"]], [2, 3])
        self.assertEqual(preview["tables"][0]["preview"][0], ["00042", "Blue pen", "3.25"])
        self.assertIsNone(preview["tables"][1]["preview"][2][1])
        data = self.call("sql-export-download", {**plan, "receipt": preview["receipt"]})
        self.assertTrue(data.startswith(b"SQLite format 3\x00"))
        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(data)
            self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall(),
                             [("counts",), ("products",)])
            self.assertEqual(db.execute("SELECT sku,typeof(sku),amount FROM products ORDER BY sku").fetchall(),
                             [("00042","text","3.25"), ("00043","text","9.00")])
            self.assertEqual(db.execute("SELECT count_id,sku,quantity,typeof(quantity) FROM counts ORDER BY count_id").fetchall(),
                             [(1,"00042",12,"integer"), (2,"00043",0,"integer"), (3,None,8,"integer")])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            db.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO counts VALUES (4,'missing',5)")
                db.commit()
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit WHERE action='download-standalone-database'").fetchone()[0], 2)

    def test_receipt_schema_stale_and_source_ownership(self):
        products, _, plan = self.plan()
        preview = self.call("sql-export-preview", plan)
        self.call("sql-export-download", plan, status=400)
        changed = {**plan, "tables": [{**plan["tables"][0], "name": "prod_other"}, plan["tables"][1]],
                   "relationships": []}
        self.call("sql-export-download", {**changed, "receipt": preview["receipt"]}, status=400)
        self.call("sql-export-download", {**plan, "receipt": preview["receipt"]}, key=self.fx.outsider, status=403)
        self.call("grant", {"id": products["id"], "user": "reader"})
        self.call("accept", {"id": products["id"]}, key=self.fx.reader)
        self.call("sql-export-describe", {"source_id": products["id"], "version": products["version"]},
                  key=self.fx.reader, status=403)
        self.call("sql-export-preview", plan, key=self.fx.reader, status=403)
        self.call("sql-export-download", {**plan, "receipt": preview["receipt"]}, key=self.fx.reader, status=403)
        self.upload("products.csv", "SKU,Name,Amount\n00042,Blue pen,3.25\n", old=products)
        self.call("sql-export-download", {**plan, "receipt": preview["receipt"]}, status=400)
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit WHERE action='download-standalone-database'").fetchone()[0],0)

    def test_bad_keys_types_and_names_fail_closed(self):
        products, counts, plan = self.plan()
        for name in ["sqlite_internal", 'name"); DROP TABLE counts;--', "spaces here", "x"*64]:
            bad = {**plan, "tables": [{**plan["tables"][0], "name": name}], "relationships": []}
            self.call("sql-export-preview", bad, status=400)
        duplicate = self.table(counts, "PrOdUcTs", [(0,"id","TEXT")])
        self.call("sql-export-preview", {**plan,"tables":[plan["tables"][0],duplicate],"relationships":[]},status=400)
        for cols, pk in [([(0,"sku","INTEGER")], "sku"), ([(0,"sku","REAL")], "sku"),
                         ([(0,"name","TEXT"),(1,"NAME","TEXT")],None)]:
            t = self.table(products,"p",cols,pk)
            self.call("sql-export-preview",{"tables":[t],"relationships":[]},status=400)
        duplicate_key = self.upload("duplicate.csv","id,value\n1,a\n1,b\n")
        blank_key = self.upload("blank.csv","id,value\n,a\n")
        overflow = self.upload("overflow.csv","id,value\n9223372036854775808,x\n")
        precise = self.upload("precise.csv","id,value\n9007199254740993,x\n")
        for source, kind in [(duplicate_key,"INTEGER"),(blank_key,"TEXT"),(overflow,"INTEGER"),(precise,"REAL")]:
            self.call("sql-export-preview",{"tables":[self.table(source,"p",[(0,"id",kind)],"id")],"relationships":[]},status=400)
        with patch.object(database_export,"MAX_ROWS",1):
            self.call("sql-export-preview",plan,status=400)

    def test_foreign_key_unmatched_and_type_mismatch(self):
        products, _, plan = self.plan()
        bad = self.upload("invalid_count.csv","id,sku\n7,does-not-exist\n")
        t = self.table(bad,"counts",[(0,"count_id","INTEGER"),(1,"sku","TEXT")],"count_id")
        self.call("sql-export-preview", {**plan,"tables":[plan["tables"][0], t]}, status=400)
        t = self.table(self.upload("numeric_count.csv","id,sku\n7,42\n"),"counts",
                       [(0,"count_id","INTEGER"),(1,"sku","INTEGER")],"count_id")
        self.call("sql-export-preview", {**plan,"tables":[plan["tables"][0], t]}, status=400)

    def test_hidden_total_and_formula_constraints(self):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["ID","QTY"]); ws.append(["00042",4]); ws.append(["00043",7])
        ws.row_dimensions[3].hidden = True
        ws.append(["total",11])
        buf = io.BytesIO(); wb.save(buf)
        source = self.upload("count.xlsx",buf.getvalue())
        plan = {"tables":[self.table(source,"counts",[(0,"sku","TEXT"),(1,"qty","INTEGER")],"sku")],"relationships":[]}
        preview = self.call("sql-export-preview",plan)
        self.assertEqual((preview["tables"][0]["row_count"],preview["tables"][0]["skipped_count"]),(1,2))
        ws.append(["00044","=1+2"]); buf=io.BytesIO(); wb.save(buf); wb.close()
        new = self.upload("formula.xlsx",buf.getvalue())
        self.call("sql-export-preview",{"tables":[self.table(new,"counts",[(0,"sku","TEXT"),(1,"qty","INTEGER")],"sku")],
                                        "relationships":[]},status=400)


if __name__ == "__main__":
    unittest.main()

import base64
import contextlib
import io
import json
import unittest

import openpyxl

import app
import store
from extract import extract
import test_workspace


class TransformationStudioTests(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def source(self, name, raw, *, base=None, key=None):
        cfg = app.defaults(extract(name, raw)[0], "reference")
        version = self.fx.call("import", {"name": name, "data": base64.b64encode(raw).decode(),
                       "base": base, "config": cfg}, key=key)["version"]
        sid = next(s["id"] for s in self.fx.call("workspace", key=key)["sources"] if s["name"] == name)
        return {"source": sid, "version": version}

    def recipe(self, **change):
        ref = self.source("original.csv", b"sku,group,date,note\n00007,A-B,10/25/2026, =1+1 \n00007,A-B,10/25/2026, =1+1 \n")
        return {**ref, "name": "cleaned.xlsx", "operations": [
            {"kind": "trim", "column": 3},
            {"kind": "normalize_date", "column": 2, "format": "%m/%d/%Y"},
            {"kind": "split", "column": 1, "delimiter": "-", "left": "part_a", "right": "part_b"},
            {"kind": "deduplicate"}], **change}

    def save(self, recipe, **change):
        preview = self.fx.call("transform-preview", recipe)
        return self.fx.call("transform-save", {**recipe, "receipt": preview["receipt"], "confirm": True, **change})

    def test_review_save_preserves_literal_cells_and_original(self):
        recipe = self.recipe()
        preview = self.fx.call("transform-preview", recipe)
        self.assertEqual(preview["sample"], [["00007", "A-B", "2026-10-25", "=1+1", "A", "B"]])
        self.assertEqual(preview["duplicates_removed"], 1)
        self.assertEqual(len(self.fx.call("workspace")["sources"]), 1)
        saved = self.fx.call("transform-save", {**recipe, "receipt": preview["receipt"], "confirm": True})
        with contextlib.closing(store.connect(self.fx.db)) as db:
            sources = store.sources(db, ("acme", "owner"))
            self.assertEqual(len(sources), 2)
            self.assertEqual(sources[0]["version"], recipe["version"])
            before = db.execute("SELECT original FROM revisions WHERE source=?", (recipe["source"],)).fetchone()[0]
            self.assertIn(b" =1+1 ", before)
            raw = db.execute("SELECT original FROM revisions WHERE source=?", (saved["source_id"],)).fetchone()[0]
            cfg = sources[1]["config"]
            self.assertEqual(cfg["role"], "reference")
            self.assertEqual(cfg["transform_provenance"]["sources"][0]["version"], recipe["version"])
            book = openpyxl.load_workbook(io.BytesIO(raw))
            self.assertEqual(book.active["A2"].value, "00007")
            self.assertEqual(book.active["D2"].value, "=1+1")
            self.assertEqual(book.active["D2"].data_type, "s")
            self.assertEqual(json.loads(book.properties.description), cfg["transform_provenance"])
            book.close()
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_append_compatible_then_deduplicate(self):
        a = self.source("one.csv", b"sku,qty\n01,1\n02,2\n")
        b = self.source("two.csv", b"sku,qty\n02,2\n03,3\n")
        req = {**a, "append": b, "name": "combined.xlsx", "operations": [{"kind": "deduplicate"}]}
        preview = self.fx.call("transform-preview", req)
        self.assertEqual((preview["input_rows"], preview["output_rows"]), (4, 3))
        self.assertEqual(preview["sample"], [["01", "1"], ["02", "2"], ["03", "3"]])
        self.assertEqual(self.save(req)["output_rows"], 3)

    def test_preview_recheck_stale_changes_and_name_collisions(self):
        body = self.recipe()
        p = self.fx.call("transform-preview", body)
        self.fx.call("transform-save", {**body, "receipt": p["receipt"], "confirm": False}, status=400)
        self.fx.call("transform-save", {**body, "name":"changed.xlsx","receipt": p["receipt"], "confirm": True}, status=400)
        self.fx.call("transform-save", {**body, "receipt": "not a receipt", "confirm": True}, status=400)
        self.source("original.csv", b"sku,group,date,note\n00007,A-B,10/25/2026,different\n", base=body["version"])
        self.fx.call("transform-save", {**body, "receipt": p["receipt"], "confirm": True}, status=400)
        self.assertEqual(len(self.fx.call("workspace")["sources"]), 1)
        a = self.source("same.xlsx", self.literal_workbook())
        self.fx.call("transform-preview", {**a, "name": "SAME.xlsx", "operations": [{"kind":"deduplicate"}]}, status=400)

    @staticmethod
    def literal_workbook(formula=False):
        w = openpyxl.Workbook()
        w.active.append(["sku", "amount"])
        w.active.append(["0007", "=1+1" if formula else "2"])
        stream = io.BytesIO()
        w.save(stream)
        w.close()
        return stream.getvalue()

    def test_excluded_formula_ambiguous_and_incompatible_rows_blocked(self):
        inputs = [
            ("formula.xlsx", self.literal_workbook(True), [{"kind":"deduplicate"}]),
            ("ambiguity.csv", b"date,sku\n01/02/2026,A\n", [{"kind":"normalize_date","column":0,"format":"%m/%d/%Y"}]),
            ("invalid.csv", b"date,sku\n2026-02-30,A\n", [{"kind":"normalize_date","column":0,"format":"%Y-%m-%d"}]),
            ("total.csv", b"sku,qty\nTotal,42\n", [{"kind":"deduplicate"}]),
            ("split.csv", b"sku,group\n01,a-b-c\n", [{"kind":"split","column":1,"delimiter":"-","left":"x","right":"y"}]),
            ("duplicate_headers.csv", b"sku,SKU\n01,2\n", [{"kind":"deduplicate"}]),
        ]
        for file, raw, operations in inputs:
            with self.subTest(file=file):
                ref = self.source(file, raw)
                self.fx.call("transform-preview", {**ref,"name":"test.xlsx","operations":operations}, status=400)
        a = self.source("a.csv", b"sku,qty\n01,1\n")
        b = self.source("b.csv", b"qty,sku\n1,01\n")
        self.fx.call("transform-preview", {**a,"append":b,"name":"combined.xlsx","operations":[]}, status=400)

    def test_non_owner_grant_and_outsider_cannot_transform_or_append(self):
        body = self.recipe()
        self.fx.call("grant", {"id": body["source"], "user":"reader"})
        self.fx.call("accept", {"id":body["source"]}, key=self.fx.reader)
        self.fx.call("transform-preview", body, key=self.fx.reader, status=403)
        self.fx.call("transform-preview", body, key=self.fx.outsider, status=403)
        own = self.source("reader.csv", b"sku,group,date,note\n01,A-B,10/25/2026,hello\n", key=self.fx.reader)
        self.fx.call("transform-preview", {**own, "append":{"source":body["source"],"version":body["version"]},
                                 "name":"copy.xlsx","operations":[]}, key=self.fx.reader, status=403)

if __name__ == "__main__":
    unittest.main()

"""Synthetic tests of the relationship builder through the actual WSGI routes."""
import base64
import io
import unittest

import app
from extract import extract
from openpyxl import Workbook
import test_workspace


class Relationships(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.call = self.fx.call

    def source(self, name, data, base=None, config=None):
        if isinstance(data, str):
            data = data.encode()
        table = extract(name, data)[0]
        cfg = app.defaults(table, "reference")
        if config:
            cfg.update(config)
        v = self.call("import", {"name":name, "base":base, "data":base64.b64encode(data).decode(),
                                "config":cfg})["version"]
        source = next(s for s in self.call("workspace")["sources"] if s["name"] == name)
        return {"id":source["id"],"version":v,"key":0}

    def preview(self, left, right, mode="many-to-one", **kw):
        return self.call("relationship-preview", {"left":left,"right":right,"cardinality":mode}, **kw)

    def test_exact_text_left_join_unmatched_and_blank(self):
        left = self.source("orders.csv", "sku,qty\n0007,3\n7,2\n0007,4\n,9\n A,1\nAb,6\n ,2\n")
        right = self.source("products.csv", "sku,name\n0007,Pen\nA,Pad\nab,Book\nunused,Clip\n,Blank\n")
        p = self.preview(left,right)
        self.assertFalse(p["blocked"])
        self.assertEqual((p["matched_rows"],p["unmatched_left_rows"],p["unmatched_right_rows"],p["result_rows"]),(2,3,3,7))
        self.assertEqual((p["left"]["blank_rows"],p["right"]["blank_rows"]),(2,1))
        self.assertEqual((p["left"]["duplicate_keys"],p["left"]["duplicate_rows"]),(1,2))
        self.assertEqual([r["status"] for r in p["preview"]],["matched","unmatched","matched","blank key","unmatched","unmatched","blank key"])
        self.assertEqual(p["preview"][0]["right_values"],["Pen"])
        self.assertEqual(p["preview"][1]["right_values"],[None])
        self.assertEqual(p["preview"][0]["left_location"],"Row 2")
        self.assertEqual(p["preview"][0]["right_location"],"Row 2")
        self.assertEqual(p,self.preview(left,right))
        # No source or stored report has been changed.
        self.assertEqual(len(self.call("workspace")["sources"]),2)

    def test_duplicate_target_and_one_to_one_left_block_without_fanout(self):
        left=self.source("a.csv","sku,qty\nx,1\nx,2\ny,3\n")
        right=self.source("b.csv","sku,name\nx,one\nx,two\ny,three\n")
        p=self.preview(left,right)
        self.assertTrue(p["blocked"])
        self.assertEqual((p["right"]["duplicate_keys"],p["right"]["duplicate_rows"]),(1,2))
        self.assertEqual(p["right"]["duplicate_sample"][0]["locations"],["Row 2","Row 3"])
        self.assertIsNone(p["result_rows"])
        self.assertEqual(p["preview"],[])
        right=self.source("b.csv","sku,name\nx,one\ny,three\n",right["version"])
        p=self.preview(left,right,"one-to-one")
        self.assertTrue(p["blocked"])
        self.assertEqual(p["preview"],[])
        self.assertFalse(self.preview(left,right)["blocked"])

    def test_range_exclusions_formula_keys_and_ragged_cells(self):
        wb=Workbook()
        ws=wb.active
        ws.append(["Title"])
        ws.append(["sku","qty"])
        ws.append(["0007","4"])
        ws.append(["=1+2","5"])
        ws.append(["002","6"])
        ws.row_dimensions[5].hidden=True
        ws.append(["Total","9"])
        ws.append(["ignore","10"])
        stream=io.BytesIO()
        wb.save(stream)
        left=self.source("count.xlsx",stream.getvalue(),config={"header":1,"end":6})
        right=self.source("lookup.csv","sku,name\n0007,Pen\n002,Hidden\nignore,No\n")
        p=self.preview(left,right)
        self.assertEqual(p["left"]["selected_rows"],4)
        self.assertEqual(p["left"]["excluded_rows"],3)
        self.assertEqual(p["result_rows"],1)
        self.assertEqual(p["preview"][0]["key"],"0007")
        # Selecting a later key column on a ragged row yields a blank, not an exception.
        ragged=self.source("ragged.csv","name,sku\nThing\nOther,0007\n")
        p=self.preview({**ragged,"key":1},right)
        self.assertEqual(p["left"]["blank_rows"],1)
        self.assertEqual(p["matched_rows"],1)

    def test_version_access_warning_and_invalid_choices(self):
        left=self.source("left.csv","sku,qty\na,1\n")
        right=self.source("right.csv","sku,name\na,Thing\n")
        meta=self.call("relationship-columns",left)
        self.assertEqual(meta["columns"],[{"index":0,"label":"Column 1: sku"},{"index":1,"label":"Column 2: qty"}])
        for bad in (True,-1,3,"0"):
            self.preview({**left,"key":bad},right,status=400)
        self.preview(left,left,status=400)
        self.preview(left,right,"cross",status=400)
        self.preview(left,right,key=self.fx.reader,status=403)
        self.call("relationship-columns",right,key=self.fx.outsider,status=403)
        for ref in (left,right):
            self.call("grant",{"id":ref["id"],"user":"reader"})
            self.call("accept",{"id":ref["id"]},key=self.fx.reader)
        self.assertEqual(self.preview(left,right,key=self.fx.reader)["matched_rows"],1)
        self.preview(left,right,key=self.fx.outsider,status=403)
        self.call("revoke",{"id":right["id"],"user":"reader"})
        self.preview(left,right,key=self.fx.reader,status=403)
        revised=self.source("right.csv","sku,name\na,New\n",right["version"])
        self.assertIn("changed",self.preview(left,right,status=400)["error"])
        self.assertEqual(self.preview(left,revised)["preview"][0]["right_values"],["New"])
        self.call("preview",{"name":"right.csv","data":""},status=400)
        self.assertIn("warning",self.preview(left,revised,status=400)["error"])

    def test_bounded_preview_counts_full_selection_and_literal_cells(self):
        left=self.source("l.csv","sku,note\n"+"".join(f"K{i},=2+2\n" for i in range(40)))
        right=self.source("r.csv","sku,name\n"+"".join(f"K{i},Item{i}\n" for i in range(30)))
        p=self.preview(left,right)
        self.assertEqual((p["matched_rows"],p["unmatched_left_rows"],p["result_rows"]),(30,10,40))
        self.assertEqual(len(p["preview"]),20)
        self.assertEqual(p["preview"][0]["left_values"],["=2+2"])
        self.assertEqual(len(p["left"]["unmatched_sample"]),10)


if __name__ == "__main__":
    unittest.main()

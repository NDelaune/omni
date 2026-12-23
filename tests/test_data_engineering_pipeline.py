"""Synthetic pipeline: source data -> reviewed transform -> relationship -> SQL file."""
import base64
import contextlib
import sqlite3
import unittest
from pathlib import Path

import app
import store
from extract import extract
import test_workspace


class DataEngineeringPipeline(unittest.TestCase):
    def setUp(self):
        self.fx=test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def source(self,name,data):
        raw=data.encode()
        cfg=app.defaults(extract(name,raw)[0],"reference")
        version=self.fx.call("import",{"name":name,"data":base64.b64encode(raw).decode(),
                                       "config":cfg,"base":None})["version"]
        sid=next(s["id"] for s in self.fx.call("workspace")["sources"] if s["name"]==name)
        return {"id":sid,"version":version}

    def test_reviewed_transform_relationship_and_portable_database(self):
        raw="sku,name,date\n00007,Practice pen,10/13/2026\n00007,Practice pen,10/13/2026\n00018,Practice pad,10/14/2026\n"
        original=self.source("products-demo.csv",raw)
        metadata=self.fx.call("transform-describe",{"source":original["id"],"version":original["version"]})
        self.assertEqual(metadata["headers"],["sku","name","date"])
        self.assertEqual(metadata["row_count"],3)
        self.fx.call("transform-describe",{"source":original["id"],"version":original["version"]},
                     key=self.fx.outsider,status=403)
        transformation={"source":original["id"],"version":original["version"],"name":"clean-products.xlsx",
                        "operations":[{"kind":"deduplicate"},{"kind":"normalize_date","column":2,"format":"%m/%d/%Y"}]}
        preview=self.fx.call("transform-preview",transformation)
        self.assertEqual((preview["input_rows"],preview["output_rows"]),(3,2))
        self.fx.call("transform-save",{**transformation,"receipt":preview["receipt"],"confirm":False},status=400)
        result=self.fx.call("transform-save",{**transformation,"receipt":preview["receipt"],"confirm":True})
        products={"id":result["source_id"],"version":result["version"]}
        self.assertEqual(self.fx.call(f"source/{original['id']}/original"),raw.encode())
        inventory=self.source("stock-demo.csv","sku,quantity\n00007,12\n")
        relation={"left":{**inventory,"key":0},"right":{**products,"key":0},"cardinality":"many-to-one"}
        joined=self.fx.call("relationship-preview",relation)
        self.assertFalse(joined["blocked"])
        self.assertEqual((joined["matched_rows"],joined["unmatched_left_rows"],joined["unmatched_right_rows"]),(1,0,1))
        self.assertEqual(joined["preview"][0]["key"],"00007")
        def tbl(ref,name,cols,pk):
            return {"source_id":ref["id"],"version":ref["version"],"name":name,
                    "columns":[{"index":i,"name":column,"type":kind} for i,(column,kind) in enumerate(cols)],
                    "primary_key":pk}
        schema={"tables":[tbl(products,"products",[("sku","TEXT"),("name","TEXT"),("count_date","TEXT")],"sku"),
                          tbl(inventory,"inventory",[("sku","TEXT"),("quantity","INTEGER")],"sku")],
                "relationships":[{"table":"inventory","column":"sku","references_table":"products","references_column":"sku"}]}
        self.fx.call("sql-export-preview",schema,key=self.fx.outsider,status=403)
        proof=self.fx.call("sql-export-preview",schema)
        blob=self.fx.call("sql-export-download",{**schema,"receipt":proof["receipt"]})
        self.assertTrue(blob.startswith(b"SQLite format 3\x00"))
        path=Path(self.fx.temp.name)/"portable.sqlite"
        path.write_bytes(blob)
        with contextlib.closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(),[])
            self.assertEqual(db.execute("SELECT sku,name,count_date FROM products ORDER BY sku").fetchall(),
                             [("00007","Practice pen","2026-10-13"),("00018","Practice pad","2026-10-14")])
            self.assertEqual(db.execute("SELECT inventory.sku,quantity,products.name FROM inventory JOIN products USING(sku)").fetchall(),
                             [("00007",12,"Practice pen")])
            names={v[0] for v in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"inventory","products"}<=names)
            self.assertFalse({"accounts","sources","revisions","grants","security_event_samples"} & names)
            fk=db.execute("PRAGMA foreign_key_list(inventory)").fetchall()
            self.assertTrue(any(row[2]=="products" and row[3]=="sku" and row[4]=="sku" for row in fk))
        self.fx.call("relationship-preview",relation,key=self.fx.outsider,status=403)
        self.fx.call("transform-preview",transformation,key=self.fx.outsider,status=403)
        self.fx.api=app.Application(self.fx.db,"http://localhost")
        self.assertEqual(self.fx.call("relationship-preview",relation)["matched_rows"],1)
        self.assertEqual(self.fx.call(f"source/{original['id']}/original"),raw.encode())


if __name__=="__main__":
    unittest.main()

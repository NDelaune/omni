import base64
from contextlib import closing
from datetime import date, timedelta
import importlib
import sqlite3
import unittest

import app
import store

workspace = importlib.import_module("test_workspace")


class InventoryCorrections(unittest.TestCase):
    def setUp(self):
        self.fx = workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.site = self.fx.call("inventory-store", {"name": "North"})["id"]
        self.other = self.fx.call("inventory-store", {"name": "South"})["id"]
        with closing(store.connect(self.fx.db)) as db, db:
            self.manager = store.issue(db, "acme", "manager")
        self.fx.call("inventory-access", {"store": self.site, "user": "manager", "role": "manager"})
        self.fx.call("inventory-access", {"store": self.site, "user": "reader", "role": "staff"})

    def payload(self, name, rows, day, key=None, site=None):
        raw = "sku,name,quantity,reorder_at\n" + "\n".join(rows) + "\n"
        src = self.fx.call("batch-import", {"name": name+".csv",
                           "data": base64.b64encode(raw.encode()).decode()}, key=key)
        return {"store": site or self.site, "source": src["source_id"], "version": src["version"],
                "counted_on":day, "columns": {"sku":0,"name":1,"quantity":2,"reorder_at":3}}

    def save(self, p, key=None):
        prev = self.fx.call("inventory-preview", p, key=key)
        return self.fx.call("inventory-save", {**p, "previous":prev["previous"],
                            "correction_revision":prev["correction_revision"]}, key=key)["batch"]

    def body(self, batch, **changes):
        return {"store":self.site, "batch":batch, "reason":"Wrong source file", **changes}

    def reverse(self, body, key=None):
        prev = self.fx.call("inventory-correction-preview", body, key=key)
        args = {**body, "receipt":prev["receipt"], "confirm":True}
        result = self.fx.call("inventory-correction-save", args, key=key)
        return prev, result, args

    def current(self):
        return {r["sku"]:r["on_hand"] for r in self.fx.call("inventory-list", {"store":self.site})["rows"]}

    def test_reverse_falls_back_and_preserves_newer_counts_and_original(self):
        old = self.save(self.payload("old", ["A,Pen,5,2","C,Box,4,1"], "2026-10-01"))
        bad = self.payload("bad", ["A,Pen,0,2","B,Clip,0,1","C,Box,0,1"], "2026-10-02", key=self.fx.reader)
        batch = self.save(bad, key=self.fx.reader)
        self.save(self.payload("new", ["C,Box,9,1"], "2026-10-03"))
        self.assertEqual(self.current(), {"A":0, "B":0, "C":9})
        body = self.body(batch)
        self.fx.call("inventory-correction-preview", body, key=self.fx.reader, status=403)
        self.fx.call("inventory-correction-preview", body, key=self.fx.outsider, status=403)
        self.fx.call("inventory-correction-preview", {**body,"store":self.other}, status=403)
        prev, result, args = self.reverse(body, key=self.manager)
        self.assertEqual((prev["changed"],prev["unknown"],prev["unchanged"]),(2,1,1))
        self.assertEqual(self.current(), {"A":5, "C":9})
        self.assertFalse(result["duplicate"])
        again = self.fx.call("inventory-correction-save", args, key=self.manager)
        self.assertTrue(again["duplicate"])
        self.fx.call("inventory-correction-save", {**args,"reason":"Different"}, key=self.manager, status=400)
        self.assertEqual(self.fx.call("inventory-item-history", {"store":self.site,"sku":"A"})["rows"][0]["on_hand"],5)
        self.assertEqual(self.fx.call("inventory-item-history", {"store":self.site,"sku":"B"})["rows"],[])
        self.assertEqual(self.fx.call("stock-review", {"store":self.site})["summary"]["out"],0)
        audit = self.fx.call("inventory-corrections", {"store":self.site}, key=self.manager)["rows"]
        entry = next(x for x in audit if x["id"]==batch)
        self.assertEqual((entry["reason"],entry["actor"],entry["source"],entry["source_id"]),
                         ("Wrong source file","manager","Restricted source",None))
        self.assertEqual(entry["source_version"],"")
        self.fx.call("inventory-corrections", {"store":self.site}, key=self.fx.reader, status=403)
        self.assertTrue(next(x for x in self.fx.call("inventory-list", {"store":self.site})["history"]
                             if x["id"]==batch)["reversed"])
        self.fx.call("delete", {"id":bad["source"]}, key=self.fx.reader, status=400)
        self.assertTrue(self.fx.call(f"source/{bad['source']}/original", key=self.fx.reader))
        self.fx.call(f"source/{bad['source']}/original", key=self.manager, status=403)
        with closing(store.connect(self.fx.db)) as db, db:
            self.assertEqual(db.execute("SELECT count(*) FROM inventory_count_rows WHERE batch_id=?", (batch,)).fetchone()[0],3)
            self.assertEqual(db.execute("SELECT count(*) FROM inventory_voids").fetchone()[0],1)
            for sql in ["UPDATE inventory_voids SET reason='changed'", "DELETE FROM inventory_voids"]:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        fresh = self.fx.call("inventory-preview", bad, key=self.fx.reader)
        self.fx.call("inventory-save", {**bad,"previous":fresh["previous"],
                     "correction_revision":fresh["correction_revision"]}, key=self.fx.reader,status=400)
        self.fx.api=app.Application(self.fx.db,"http://localhost")
        self.assertEqual(self.current(),{"A":5,"C":9})

    def test_void_changes_stale_preview_even_when_latest_id_unchanged(self):
        a = self.save(self.payload("first", ["X,Pen,4,1"], "2026-10-01"))
        b = self.save(self.payload("recent", ["X,Pen,7,1"], "2026-10-02"))
        new = self.payload("next", ["X,Pen,8,1"], "2026-10-03")
        p = self.fx.call("inventory-preview", new)
        old_review = self.fx.call("inventory-correction-preview",self.body(b))
        self.reverse(self.body(a))
        self.assertEqual(self.current(),{"X":7})
        self.fx.call("inventory-save", {**new,"previous":p["previous"],"correction_revision":p["correction_revision"]},status=400)
        self.fx.call("inventory-correction-save",{**self.body(b),"receipt":old_review["receipt"],"confirm":True},status=400)
        stale = self.fx.call("inventory-correction-preview",self.body(b))
        self.fx.call("inventory-correction-save",{**self.body(b,reason="Changed reason"),
                     "receipt":stale["receipt"],"confirm":True},status=400)
        self.fx.call("inventory-correction-save",{**self.body(b),"receipt":stale["receipt"],"confirm":False},status=400)
        self.save(new)
        self.fx.call("inventory-correction-save",{**self.body(b),"receipt":stale["receipt"],"confirm":True},status=400)
        self.assertEqual(self.current(),{"X":8})

    def test_discrepancy_and_stock_balance_exclude_reversed(self):
        start=(date.today()-timedelta(days=4)).isoformat()
        middle=(date.today()-timedelta(days=3)).isoformat()
        end=(date.today()-timedelta(days=2)).isoformat()
        self.save(self.payload("opening", ["A,Pen,9,2"], start))
        self.save(self.payload("closing", ["A,Pen,10,2"], end))
        bad = self.save(self.payload("bad-date", ["A,Pen,0,2"], end))
        self.save(self.payload("other", ["A,Pen,0,2"], end, site=self.other))
        mov=f"store_id,sku,movement_date,movement_id,kind,quantity\n{self.site},A,{middle},m1,receipt,1\n"
        src=self.fx.call("batch-import", {"name":"movements.csv","data":base64.b64encode(mov.encode()).decode()})
        reconc={"store":self.site,"sku":"A","source":src["source_id"],"version":src["version"],
                "opening_date":start,"closing_date":end,"complete":True,"boundaries_clear":True}
        self.assertIsNone(self.fx.call("inventory-discrepancy", reconc)["variance"])
        self.assertEqual(self.fx.call("stock-balance", {})["rows"],[])
        self.reverse(self.body(bad))
        self.assertEqual(self.fx.call("inventory-discrepancy", reconc)["variance"],0)
        self.assertEqual(self.fx.call("stock-balance", {})["rows"][0]["donor"],"North")

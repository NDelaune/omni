"""Integrated drill for product identities, movement evidence and count reversal."""
import base64
import contextlib
import unittest

import app
import store
from extract import extract
import test_workspace

COLS = {"sku": 0, "name": 1, "quantity": 2, "reorder_at": 3}

class OperationsControls(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.site = self.fx.call("inventory-store", {"name": "Practice shop"})["id"]

    def source(self, name, text):
        raw = text.encode()
        cfg = app.defaults(extract(name, raw)[0], "reference")
        revision = self.fx.call("import", {"name": name, "data": base64.b64encode(raw).decode(),
                                           "base": None, "config": cfg})["version"]
        sid = next(x["id"] for x in self.fx.call("workspace")["sources"] if x["name"] == name)
        return {"source": sid, "version": revision}

    def count_payload(self, name, sku, qty, day, **kwargs):
        return {"store": self.site, "counted_on": day, "columns": COLS, **kwargs,
                **self.source(name, f"sku,name,quantity,reorder_at\n{sku},Practice pen,{qty},2\n")}

    def save(self, body):
        preview = self.fx.call("inventory-preview", body)
        extra = {k: preview[k] for k in ("previous", "identity_receipt", "correction_revision")
                 if k in preview}
        return self.fx.call("inventory-save", {**body, **extra})

    def test_alias_to_ledger_to_correction(self):
        self.save(self.count_payload("opening.csv", "00007", 4, "2026-10-01"))
        mapping = {"store": self.site, "source_system": "Supplier example",
                   "alternate": "V-007", "canonical": "00007",
                   "evidence": "Synthetic supplier item cross-reference confirmed", "confirmed": True}
        self.fx.call("product-identity-approve", mapping)
        closing = self.count_payload("close.csv", "V-007", 12, "2026-10-04",
                                     source_system="Supplier example")
        saved = self.save(closing)
        rows = self.fx.call("inventory-list", {"store": self.site})["rows"]
        self.assertEqual([(r["sku"], r["on_hand"]) for r in rows], [("00007",12)])
        movement = self.source("events.csv", "store_id,sku,movement_date,movement_id,kind,quantity\n"
                               f"{self.site},00007,2026-10-02,R001,receipt,10\n"
                               f"{self.site},00007,2026-10-03,S001,sale,3\n")
        m = {"store": self.site, **movement}
        movement_review = self.fx.call("inventory-movement-preview", m)
        self.fx.call("inventory-movement-save", {**m, "confirm": True, "receipt": movement_review["receipt"]})
        q = {"store": self.site, "sku": "00007", "opening_date": "2026-10-01",
             "closing_date": "2026-10-04", "complete": True, "boundaries_clear": True}
        result = self.fx.call("inventory-movement-reconcile", q)
        self.assertEqual((result["opening"],result["actual"],result["expected"],result["variance"]),
                         (4,12,11,1))
        pending = self.count_payload("replacement.csv", "V-007", 11, "2026-10-04",
                                     source_system="Supplier example")
        stale = self.fx.call("inventory-preview", pending)
        correction = {"store":self.site,"batch":saved["batch"],"reason":"Synthetic miscount"}
        receipt = self.fx.call("inventory-correction-preview",correction)["receipt"]
        self.fx.call("inventory-correction-save",{**correction,"receipt":receipt,"confirm":True})
        self.assertEqual(self.fx.call("inventory-list",{"store":self.site})["rows"][0]["on_hand"],4)
        invalid = self.fx.call("inventory-movement-reconcile",q)
        self.assertIsNone(invalid["variance"])
        self.fx.call("inventory-save", {**pending, **{k: stale[k] for k in
                     ("previous","correction_revision","identity_receipt") if k in stale}}, status=400)
        self.save(pending)
        final = self.fx.call("inventory-movement-reconcile",q)
        self.assertEqual((final["expected"], final["actual"], final["variance"]),(11,11,0))
        self.fx.api = app.Application(self.fx.db,"http://localhost")
        self.assertEqual(self.fx.call("inventory-movement-reconcile",q)["variance"],0)
        self.fx.call("inventory-movement-list",{"store":self.site},key=self.fx.outsider,status=403)
        self.fx.call("product-identities",{"store":self.site},key=self.fx.outsider,status=403)
        self.fx.call("inventory-corrections",{"store":self.site},key=self.fx.outsider,status=403)
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inventory_voids").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inventory_identity_provenance").fetchone()[0],2)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")

if __name__ == "__main__":
    unittest.main()

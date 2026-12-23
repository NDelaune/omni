import unittest
import contextlib
import importlib

import app
import inventory
import store

import test_inventory
workspace = importlib.import_module("test_workspace")


class ProductIdentity(unittest.TestCase):
    def setUp(self):
        self.fx = test_inventory.Inventory()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.call = self.fx.fx.call
        self.site = self.fx.open_store("North")
        self.other = self.fx.open_store("South")
        first = self.fx.source("canonical.csv", "00007,Pad,5,2\n00008,Pen,8,3\n")
        self.fx.save(self.site, first, "2026-10-01")
        self.fx.save(self.other, first, "2026-10-01")
        with contextlib.closing(store.connect(self.fx.fx.db)) as db, db:
            self.manager_key = store.issue(db, "acme", "manager")
            inventory.set_store_access(db, ("acme", "owner"), self.site, "manager", "manager")
            inventory.set_store_access(db, ("acme", "owner"), self.site, "reader", "staff")

    def rule(self, alternate="VEN-001", canonical="00007", system="Vendor CSV", site=None, **kw):
        return {"store": self.site if site is None else site, "source_system": system,
                "alternate": alternate, "canonical": canonical, "evidence": "Catalog match",
                "confirmed": True, **kw}

    def receive(self, data, name="alternate.csv", day="2026-10-02", system="Vendor CSV", site=None):
        body = self.fx.payload(self.site if site is None else site, self.fx.source(name, data), day)
        return {**body, "source_system": system}

    def save(self, b, preview=None, **kwargs):
        if preview is None: preview = self.call("inventory-preview", b)
        return self.call("inventory-save", {**b, "previous": preview["previous"],
            "identity_receipt": preview["identity_receipt"]}, **kwargs)

    def test_manager_approves_and_future_imports_remember_exact_codes(self):
        rid = self.call("product-identity-approve", self.rule(), key=self.manager_key)["id"]
        self.assertTrue(self.call("product-identity-approve", self.rule())["duplicate"])
        self.call("product-identity-approve", self.rule("00008","00008"), key=self.manager_key)
        b = self.receive("VEN-001,Pad,9,2\n00008,Pen,6,3\n")
        p = self.call("inventory-preview", b)
        self.assertEqual([(r["original_code"], r["sku"]) for r in p["sample"]],
                         [("VEN-001","00007"), ("00008","00008")])
        self.assertEqual(self.fx.view(self.site)["rows"][0]["on_hand"], 5)
        result = self.save(b,p)
        self.assertTrue(self.save(b,p)["duplicate"])
        self.assertEqual([(r["sku"],r["on_hand"]) for r in self.fx.view(self.site)["rows"]],
                         [("00007",9),("00008",6)])
        with contextlib.closing(store.connect(self.fx.fx.db)) as db:
            got = db.execute("SELECT original_code,identity_id FROM inventory_identity_provenance WHERE batch_id=? AND sku=?", (result["batch"],"00007")).fetchone()
            self.assertEqual(tuple(got),("VEN-001",rid))
        self.fx.fx.api = app.Application(self.fx.fx.db,"http://localhost")
        self.save(self.receive("VEN-001,Pad,7,2\n",name="new.csv",day="2026-10-03"))
        self.assertEqual(self.fx.view(self.site)["rows"][0]["on_hand"],7)
        self.assertEqual(len(self.call("product-identities", {"store":self.site})["rules"]),2)
        self.assertEqual(self.call("product-identities", {"store":self.site},key=self.fx.fx.reader)["rules"],[])

    def test_scope_and_conflicts_fail_closed(self):
        self.call("product-identity-approve", self.rule())
        self.call("product-identity-approve", self.rule(canonical="00008"), status=400)
        self.call("product-identity-approve", self.rule("00008","00007"), status=400)
        self.call("product-identity-approve", self.rule(canonical="7"), status=400)
        self.call("product-identity-approve", self.rule(confirmed=False), status=400)
        self.call("product-identity-approve", self.rule(), key=self.fx.fx.reader, status=403)
        self.call("product-identities", {"store":self.site},key=self.fx.fx.outsider,status=403)
        self.call("product-identity-approve", self.rule(site=self.other),key=self.manager_key,status=403)
        b = self.receive("VEN-001,Pad,9,2\n")
        for replacement in ({"source_system":"vendor csv"},{"store":self.other}):
            self.call("inventory-preview", {**b,**replacement},status=400)
        self.call("inventory-preview", self.receive("ven-001,Pad,9,2\n",name="wrong-case.csv"),status=400)
        self.call("product-identity-approve", self.rule("VEN-002","00007"))
        self.call("inventory-preview", self.receive("VEN-001,Pad,9,2\nVEN-002,Pad,9,2\n",name="double.csv"),status=400)

    def test_stale_preview_revocation_and_duplicate_reinterpretation(self):
        rid = self.call("product-identity-approve", self.rule())["id"]
        b = self.receive("VEN-001,Pad,9,2\n")
        p = self.call("inventory-preview",b)
        self.call("inventory-save",{**b,"previous":p["previous"]},status=400)
        self.call("product-identity-revoke",{"store":self.site,"id":rid,"confirmed":True},
                  key=self.fx.fx.reader,status=403)
        self.call("product-identity-revoke",{"store":self.site,"id":rid,"confirmed":True},
                  key=self.manager_key)
        self.call("product-identity-approve",self.rule(canonical="00008"))
        self.save(b,p,status=400)
        p2=self.call("inventory-preview",b)
        self.save(b,p2)
        # Same exact source cannot be reinterpreted using the native code.
        self.call("inventory-save",{**b,"source_system":"","previous":p2["previous"]},status=400)
        self.assertEqual(self.fx.view(self.site)["rows"][1]["on_hand"],9)
        rules = self.call("product-identities",{"store":self.site})["rules"]
        self.assertEqual(rules[1]["revoked_by"],"manager")

    def test_unknown_native_reuse_conflict(self):
        self.call("product-identity-approve", self.rule())
        b=self.receive("VEN-001,Other item,7,2\n", name="native.csv",system="")
        self.save(b)
        b=self.receive("VEN-001,Pad,9,2\n",name="supplier.csv")
        self.call("inventory-preview", b,status=400)


if __name__ == "__main__":
    unittest.main()


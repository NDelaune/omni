import base64
import importlib
import unittest
from contextlib import closing

import app
import inventory
import store
from extract import extract

workspace = importlib.import_module("test_workspace")


class InventoryRoles(unittest.TestCase):
    def setUp(self):
        self.fx = workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.owner = ("acme", "owner")
        self.staff = ("acme", "reader")
        self.manager = ("acme", "manager")
        with closing(store.connect(self.fx.db)) as db, db:
            self.manager_key = store.issue(db, *self.manager)
        self.site = self.fx.call("inventory-store", {"name": "North"})["id"]
        self.other = self.fx.call("inventory-store", {"name": "South"})["id"]

    def grant(self, who, user, role, site=None):
        with closing(store.connect(self.fx.db)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return inventory.set_store_access(db, who, self.site if site is None else site, user, role)

    def source(self, key, name):
        raw = b"sku,quantity\n0007,4\n"
        tbl = extract(name, raw)[0]
        version = self.fx.call("import", {
            "name": name, "data": base64.b64encode(raw).decode(), "base": None,
            "config": app.defaults(tbl, "reference"),
        }, key=key)["version"]
        sid = next(s["id"] for s in self.fx.call("workspace", key=key)["sources"] if s["name"] == name)
        return {"source": sid, "version": version}

    def payload(self, ref, site=None):
        return {"store": self.site if site is None else site, "counted_on": "2026-10-01",
                "columns": {"sku": 0, "quantity": 1, "name": None, "reorder_at": None}, **ref}

    def test_assigned_staff_records_counts_and_managers_only_review(self):
        staff_source = self.source(self.fx.reader, "staff-private-count.csv")
        self.grant(self.owner, self.staff[1], "staff")
        self.grant(self.owner, self.manager[1], "manager")
        self.assertEqual(self.fx.call("inventory-stores", key=self.fx.reader)["stores"],
                         [{"id": self.site, "name": "North", "role": "staff"}])
        self.assertEqual(self.fx.call("inventory-stores", key=self.manager_key)["stores"],
                         [{"id": self.site, "name": "North", "role": "manager"}])
        self.assertEqual(self.fx.call("inventory-stores", key=self.fx.outsider)["stores"], [])
        body = self.payload(staff_source)
        self.fx.call("inventory-preview", self.payload(staff_source, self.other), key=self.fx.reader, status=403)
        self.fx.call("inventory-list", {"store": self.other}, key=self.manager_key, status=403)
        pending = self.fx.call("inventory-preview", body, key=self.fx.reader)
        self.fx.call("inventory-save", {**body, "previous": pending["previous"]}, key=self.fx.reader)
        managed = self.fx.call("inventory-list", {"store": self.site}, key=self.manager_key)
        self.assertEqual(managed["store"]["role"], "manager")
        self.assertEqual(managed["rows"][0]["on_hand"], 4)
        self.assertEqual(managed["rows"][0]["source"], "Restricted source")
        self.assertIsNone(managed["rows"][0]["source_id"])
        self.assertEqual(managed["rows"][0]["location"], "")
        self.assertEqual(managed["history"][0]["source_version"], "")
        self.assertEqual(self.fx.call("inventory-list", {"store": self.site})["rows"][0]["source"], "Restricted source")
        self.assertEqual(self.fx.call("inventory-list", {"store": self.site}, key=self.fx.reader)["rows"][0]["source"],
                         "staff-private-count.csv")
        owner_source = self.source(self.fx.owner, "owner-private-count.csv")
        self.fx.call("inventory-preview", self.payload(owner_source), key=self.fx.reader, status=403)
        manager_source = self.source(self.manager_key, "manager-count.csv")
        self.fx.call("inventory-save", {**self.payload(manager_source), "previous": 0},
                     key=self.manager_key, status=403)
        self.fx.call(f"source/{staff_source['source']}/original", key=self.manager_key, status=403)

    def test_owner_only_assignments_revocation_and_tenant_separation(self):
        self.grant(self.owner, self.staff[1], "staff")
        with self.assertRaises(PermissionError):
            self.grant(self.staff, self.manager[1], "manager")
        with self.assertRaises(ValueError):
            self.grant(self.owner, self.owner[1], "staff")
        with self.assertRaises(ValueError):
            self.grant(self.owner, "unprovisioned", "staff")
        with self.assertRaises(ValueError):
            self.grant(self.owner, self.manager[1], "owner")
        with closing(store.connect(self.fx.db)) as db:
            self.assertEqual(inventory.list_store_access(db, self.owner, self.site),
                             [{"user": self.staff[1], "role": "staff"}])
            with self.assertRaises(PermissionError):
                inventory.list_store_access(db, self.staff, self.site)
            with self.assertRaises(PermissionError):
                inventory.store_access(db, ("otherco", self.staff[1]), self.site)
        self.grant(self.owner, self.staff[1], None)
        self.fx.call("inventory-list", {"store": self.site}, key=self.fx.reader, status=403)
        with closing(store.connect(self.fx.db)) as db:
            self.assertEqual(inventory.list_store_access(db, self.owner, self.site), [])

    def test_revoking_independent_source_grant_hides_inventory_evidence(self):
        self.grant(self.owner, self.manager[1], "manager")
        own = self.source(self.fx.owner, "owner-count.csv")
        body = self.payload(own)
        previous = self.fx.call("inventory-preview", body)["previous"]
        self.fx.call("inventory-save", {**body, "previous": previous})
        self.fx.call("grant", {"id": own["source"], "user": self.manager[1]})
        self.fx.call("accept", {"id": own["source"]}, key=self.manager_key)
        before = self.fx.call("inventory-list", {"store": self.site}, key=self.manager_key)
        self.assertEqual(before["rows"][0]["source_id"], own["source"])
        self.fx.call("revoke", {"id": own["source"], "user": self.manager[1]})
        after = self.fx.call("inventory-list", {"store": self.site}, key=self.manager_key)
        self.assertEqual(after["rows"][0]["on_hand"], 4)
        self.assertIsNone(after["rows"][0]["source_id"])

    def test_item_history_access_and_private_source(self):
        self.grant(self.owner, self.staff[1], "staff")
        self.grant(self.owner, self.manager[1], "manager")
        src = self.source(self.fx.reader, "private-history.csv")
        b = self.payload(src)
        self.fx.call("inventory-save", {**b, "previous": self.fx.call("inventory-preview", b, key=self.fx.reader)["previous"]}, key=self.fx.reader)
        body = {"store": self.site, "sku": "0007"}
        for key in (self.fx.owner, self.fx.reader, self.manager_key):
            row = self.fx.call("inventory-item-history", body, key=key)["rows"][0]
            self.assertEqual(row["on_hand"], 4)
            self.assertNotIn("source_id", row)
            self.assertNotIn("source", row)
            self.assertNotIn("location", row)
        self.fx.call("inventory-item-history", {**body, "store": self.other}, key=self.manager_key, status=403)
        self.fx.call("inventory-item-history", body, key=self.fx.outsider, status=403)
        self.grant(self.owner, self.staff[1], None)
        self.fx.call("inventory-item-history", body, key=self.fx.reader, status=403)

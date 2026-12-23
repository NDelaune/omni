import base64
import contextlib
from datetime import date, timedelta
import importlib
import unittest

import app
import store

workspace = importlib.import_module("test_workspace")


class StoreOperations(unittest.TestCase):
    def setUp(self):
        self.fx = workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            self.clerk = store.issue(db, "acme", "clerk")

    def add_store(self, name):
        return self.fx.call("inventory-store", {"name": name})["id"]

    def batch(self, name, text, key=None, status=200):
        return self.fx.call("batch-import", {
            "name": name, "data": base64.b64encode(text.encode()).decode(),
        }, key=key, status=status)

    def test_staff_mapping_delivery_manager_scope_and_private_files(self):
        today = date.today()
        north, south = self.add_store("North"), self.add_store("South")
        for person, role in (("clerk", "staff"), ("reader", "manager")):
            self.fx.call("inventory-access", {"store": north, "user": person, "role": role})
        members = self.fx.call("inventory-access-list", {"store": north})["members"]
        self.assertEqual(members, [{"user": "clerk", "role": "staff"}, {"user": "reader", "role": "manager"}])
        raw = "Barcode,Stock count,Reorder threshold\n00007,1,3\n00008,0,2\n"
        first = self.batch("north-start.csv", raw, self.clerk)
        first_cols = {"sku": 0, "quantity": 1, "name": None, "reorder_at": 2}
        args = {"store": north, "source": first["source_id"], "version": first["version"],
                "counted_on": (today - timedelta(days=8)).isoformat(), "columns": first_cols}
        pre = self.fx.call("inventory-preview", args, key=self.clerk)
        self.fx.call("inventory-save", {**args, "previous": pre["previous"], "remember_mapping": True},
                     key=self.clerk)
        second = self.batch("north-reordered.csv", "Stock count,Reorder threshold,Barcode\n10,3,00007\n", self.clerk)
        reordered = self.fx.call("inventory-source", {"store": north, "source": second["source_id"]}, key=self.clerk)
        self.assertTrue(reordered["saved_mapping"])
        self.assertEqual(reordered["suggested"], {"sku": 2, "quantity": 0, "name": None, "reorder_at": 1})

        # Manager's review shows only assigned stores, never original staff files.
        response = self.fx.call("stock-review", {"days": 7}, key=self.fx.reader)
        self.assertEqual(response["summary"]["overdue"], 2)
        self.assertEqual(response["summary"]["out"], 1)
        self.assertEqual(response["summary"]["low"], 1)
        self.assertEqual({r["store"] for r in response["rows"]}, {"North"})
        self.assertEqual([r["sku"] for r in self.fx.call("stock-review", {"flag": "out"},
                                                            key=self.fx.reader)["rows"]], ["00008"])
        self.fx.call("stock-review", {"store": south}, key=self.fx.reader, status=403)
        self.fx.call("stock-review", {"store": north}, key=self.fx.outsider, status=403)
        self.fx.call(f"source/{first['source_id']}/original", key=self.fx.reader, status=403)
        self.fx.call("inventory-preview", args, key=self.fx.reader, status=403)
        self.fx.call("inventory-access", {"store": north, "user": "reader", "role": None})
        self.assertEqual(self.fx.call("stock-review", {}, key=self.fx.reader)["rows"], [])

    def test_batch_collision_and_shared_store_creation(self):
        first = self.batch("catalog.csv", "sku,qty\nA,3\n")
        self.assertEqual(first["status"], "imported")
        self.assertEqual(self.batch("catalog.csv", "sku,qty\nA,3\n")["status"], "unchanged")
        self.batch("catalog.csv", "sku,qty\nA,8\n", status=400)
        self.assertEqual(self.fx.call(f"source/{first['source_id']}/original"), b"sku,qty\nA,3\n")
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            self.clerk = store.issue(db, "acme", "clerk", ttl_days=30)
        self.fx.api = app.Application(self.fx.db, "http://localhost", shared=True)
        self.fx.call("inventory-store", {"name": "Unassigned shop"}, key=self.clerk, status=403)
        self.assertEqual(self.fx.call("inventory-stores", key=self.clerk)["stores"], [])

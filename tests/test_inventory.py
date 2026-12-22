import base64
import contextlib
import importlib
import json
import unittest

import app
import store
from extract import extract

workspace = importlib.import_module("test_workspace")
COLS = {"sku": 0, "name": 1, "quantity": 2, "reorder_at": 3}


class Inventory(unittest.TestCase):
    def setUp(self):
        self.fx = workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def source(self, name, lines, base=None):
        raw = ("sku,item_name,on_hand,reorder_at\n" + lines).encode()
        tables = extract(name, raw)
        version = self.fx.call("import", {
            "name": name, "data": base64.b64encode(raw).decode(),
            "base": base, "config": app.defaults(tables[0], "reference"),
        })["version"]
        sid = next(s["id"] for s in self.fx.call("workspace")["sources"] if s["name"] == name)
        return {"source": sid, "version": version}

    def open_store(self, name):
        return self.fx.call("inventory-store", {"name": name})["id"]

    def payload(self, sid, src, day):
        return {"store": sid, "counted_on": day, "columns": COLS, **src}

    def save(self, sid, src, day):
        b = self.payload(sid, src, day)
        preview = self.fx.call("inventory-preview", b)
        ans = self.fx.call("inventory-save", {**b, "previous": preview["previous"]})
        return preview, ans

    def view(self, sid, **kwargs):
        return self.fx.call("inventory-list", {"store": sid, **kwargs})

    def test_store_counts_keep_zero_unknown_and_history_distinct(self):
        first = self.open_store("Downtown")
        self.assertEqual(self.open_store(" downtown "), first)
        second = self.open_store("Uptown")
        old = self.source("oct.csv", "00007,Pad,4,5\n00018,Pen,7,2\n00022,Label,0,3\n")
        d = self.fx.call("inventory-source", {"source": old["source"]})
        self.assertEqual(d["suggested"], COLS)
        clean, saved = self.save(first, old, "2026-10-01")
        self.assertEqual((clean["item_count"], clean["out"], clean["low"]), (3, 1, 1))
        self.assertFalse(saved["duplicate"])
        self.save(second, old, "2026-10-01")
        newer = self.source("nov.csv", "00007,Pad,12,5\n")
        self.save(first, newer, "2026-11-01")
        older = self.source("sept.csv", "00007,Pad,2,5\n")
        historic, _ = self.save(first, older, "2026-09-01")
        self.assertEqual(historic["historical"], 1)
        current = self.view(first)
        rows = {r["sku"]: r for r in current["rows"]}
        self.assertEqual(rows["00007"]["on_hand"], 12)
        self.assertEqual(rows["00018"]["on_hand"], 7)  # Omitted did not become zero.
        self.assertEqual(rows["00018"]["counted_on"], "2026-10-01")
        self.assertEqual(rows["00022"]["status"], "out")
        self.assertEqual(self.view(second)["rows"][0]["on_hand"], 4)
        self.assertEqual(self.view(first, attention=True)["rows"][0]["sku"], "00022")
        self.assertEqual(self.view(first, query="pad")["rows"][0]["sku"], "00007")
        self.assertEqual(len(current["history"]), 3)
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM inventory_count_rows").fetchone()[0], 8)
        # App instance restart/reopen keeps normalized SQL inventory.
        restarted = app.Application(self.fx.db, "http://localhost")
        self.fx.api = restarted
        self.assertEqual(self.view(first)["rows"], current["rows"])

    def test_preview_does_not_post_and_retries_are_idempotent(self):
        sid = self.open_store("Test shop")
        src = self.source("counts.csv", "a1,Item,10,2\n")
        b = self.payload(sid, src, "2026-10-01")
        first_preview = self.fx.call("inventory-preview", b)
        self.assertEqual(self.view(sid)["summary"]["items"], 0)
        answer = self.fx.call("inventory-save", {**b, "previous": first_preview["previous"]})
        retry = self.fx.call("inventory-save", {**b, "previous": first_preview["previous"]})
        self.assertEqual(retry["batch"], answer["batch"])
        self.assertTrue(retry["duplicate"])
        new_date = {**b, "counted_on": "2026-10-02"}
        self.fx.call("inventory-save", {**new_date, "previous": first_preview["previous"]}, status=400)
        updated = self.source("counts.csv", "a1,Item,20,2\n", base=src["version"])
        self.fx.call("inventory-preview", b, status=400)
        self.save(sid, updated, "2026-10-02")
        self.assertEqual(self.view(sid)["rows"][0]["on_hand"], 20)
        self.assertEqual(len(self.view(sid)["history"]), 2)
        self.fx.call("delete", {"id": updated["source"]})
        self.assertEqual(self.view(sid)["summary"]["items"], 0)

    def test_invalid_input_cannot_post_and_owned_store_is_private(self):
        sid = self.open_store("Owner shop")
        bad = self.source("duplicate.csv", "00007,Pad,4,5\n00007,Pad,9,5\n")
        self.fx.call("inventory-preview", self.payload(sid, bad, "2026-10-01"), status=400)
        bad = self.source("negative.csv", "00007,Pad,-2,5\n")
        self.fx.call("inventory-preview", self.payload(sid, bad, "2026-10-01"), status=400)
        self.fx.call("inventory-preview", self.payload(sid, bad, "2026-02-30"), status=400)
        self.assertEqual(self.view(sid)["summary"]["items"], 0)
        self.assertEqual(self.fx.call("inventory-stores", key=self.fx.reader)["stores"], [])
        self.fx.call("inventory-list", {"store": sid}, key=self.fx.reader, status=403)
        self.fx.call("inventory-list", {"store": sid}, key=self.fx.outsider, status=403)
        self.fx.call("grant", {"id": bad["source"], "user": "reader"})
        self.fx.call("accept", {"id": bad["source"]}, key=self.fx.reader)
        self.fx.call("inventory-source", {"source": bad["source"]}, key=self.fx.reader, status=403)

    def test_item_history_preserves_real_snapshots(self):
        site, other = self.open_store("History"), self.open_store("Different")
        old = self.source("history-oct.csv", "00007,Pad,4,5\n")
        new = self.source("history-nov.csv", "00007,Pad,0,5\n")
        missing = self.source("history-mid.csv", "00018,Pen,3,2\n")
        self.save(site, new, "2026-11-01")
        self.save(site, old, "2026-10-01")  # backdated import
        self.save(site, missing, "2026-10-15")
        self.save(other, old, "2026-12-01")
        report = self.fx.call("inventory-item-history", {"store": site, "sku": "00007"})
        self.assertEqual([(r["counted_on"], r["on_hand"]) for r in report["rows"]],
                         [("2026-11-01", 0), ("2026-10-01", 4)])
        self.assertEqual(report["rows"][0]["status"], "out")
        self.assertFalse(report["has_older"])
        self.assertEqual(self.fx.call("inventory-item-history", {"store": site, "sku": "7"})["rows"], [])
        self.fx.call("inventory-item-history", {"store": site, "sku": ""}, status=400)
        self.fx.call("inventory-item-history", {"store": site, "sku": "00007"}, key=self.fx.reader, status=403)
        self.fx.call("inventory-item-history", {"store": site, "sku": "00007"}, key=self.fx.outsider, status=403)

    def test_item_history_limit_and_same_day_order(self):
        site = self.open_store("Limit test")
        ref = self.source("history-many.csv", "00007,Pad,4,5\n")
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            for i in range(101):
                batch = db.execute(
                    """INSERT INTO inventory_batches(store_id,source_id,source_version,counted_on,recorded_at,import_key)
                       VALUES(?,?,?,?,?,?)""",
                    (site, ref["source"], ref["version"], "2026-11-01", "2026-11-01", str(i)),
                ).lastrowid
                db.execute("INSERT INTO inventory_count_rows VALUES(?,?,?,?,?,?)",
                           (batch, "00007", "Pad", i, 5, "Row 1"))
        report = self.fx.call("inventory-item-history", {"store": site, "sku": "00007"})
        self.assertTrue(report["has_older"])
        self.assertEqual(len(report["rows"]), 100)
        self.assertEqual([r["on_hand"] for r in report["rows"]], list(range(100, 0, -1)))

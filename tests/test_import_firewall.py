import base64
import unittest
import app
from extract import extract
import test_workspace


class ImportFirewall(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.sid = self.fx.call("inventory-store", {"name": "Practice shop"})["id"]
        self.store(self.file("baseline.csv", [(f"{i:05}", 100) for i in range(12)]))

    def file(self, name, rows, day="2026-10-02"):
        raw = ("SKU,Quantity\n" + "\n".join(f"{sku},{q}" for sku, q in rows) + "\n").encode()
        head = self.fx.call("import", {"name": name, "data": base64.b64encode(raw).decode(),
                  "base": None, "config": app.defaults(extract(name, raw)[0], "reference")})["version"]
        sid = next(s["id"] for s in self.fx.call("workspace")["sources"] if s["name"] == name)
        return {"store": self.sid, "source": sid, "version": head, "counted_on": day,
                "columns": {"sku": 0, "quantity": 1, "name": None, "reorder_at": None}}
    def preview(self, body):
        return self.fx.call("inventory-preview", body)
    def store(self, body):
        p = self.preview(body)
        return self.fx.call("inventory-save", {**body, "previous": p["previous"],
                   "quality_acknowledged": bool(p["quality_warnings"]), "quality_receipt": p["quality_receipt"]})
    def items(self):
        return {r["sku"]: r for r in self.fx.call("inventory-list", {"store": self.sid})["rows"]}

    def test_normal_partial_count_preserves_omissions(self):
        body = self.file("partial.csv", [(f"{i:05}", 97) for i in range(7)])
        p = self.preview(body)
        self.assertEqual(p["quality_warnings"], [])
        self.store(body)
        self.assertEqual(self.items()["00000"]["on_hand"], 97)
        self.assertEqual(self.items()["00011"]["on_hand"], 100)

    def test_large_omission_requires_exact_acknowledgement(self):
        body = self.file("short.csv", [("00000", 100)])
        p = self.preview(body)
        self.assertEqual([w["code"] for w in p["quality_warnings"]], ["many_omitted"])
        self.fx.call("inventory-save", {**body, "previous": p["previous"]}, status=400)
        self.fx.call("inventory-save", {**body, "previous": p["previous"], "quality_acknowledged": True}, status=400)
        self.fx.call("inventory-save", {**body, "previous": p["previous"], "quality_acknowledged": False,
                     "quality_receipt": p["quality_receipt"]}, status=400)
        self.assertEqual(len(self.items()), 12)
        self.store(body)
        self.assertEqual(len(self.items()), 12)

    def test_large_quantity_swing_and_changed_payload(self):
        body = self.file("swing.csv", [(f"{i:05}", 1 if i == 0 else 100) for i in range(12)])
        p = self.preview(body)
        self.assertEqual([w["code"] for w in p["quality_warnings"]], ["large_quantity_change"])
        args = {**body, "previous": p["previous"], "quality_acknowledged": True,
                "quality_receipt": p["quality_receipt"]}
        self.fx.call("inventory-save", {**args, "counted_on": "2026-10-03"}, status=400)
        self.fx.call("inventory-save", {**args, "remember_mapping": True}, status=400)
        self.assertEqual(self.items()["00000"]["on_hand"], 100)
        result = self.fx.call("inventory-save", args)
        self.assertEqual(result["quality_reviewed"], ["large_quantity_change"])
        self.assertEqual(self.items()["00000"]["on_hand"], 1)
        self.assertTrue(self.fx.call("inventory-save", args)["duplicate"])

    def test_stale_preview_after_another_count(self):
        body = self.file("short.csv", [("00000", 100)], "2026-10-03")
        p = self.preview(body)
        self.store(self.file("other.csv", [(f"{i:05}", 99) for i in range(12)]))
        self.fx.call("inventory-save", {**body, "previous": p["previous"],
                     "quality_receipt": p["quality_receipt"], "quality_acknowledged": True}, status=400)
        new = self.preview(body)
        self.assertNotEqual(p["quality_receipt"], new["quality_receipt"])

    def test_historical_partial_and_invalid_hard_blocks(self):
        old = self.file("history.csv", [("00000", 1)], "2026-10-01")
        self.assertEqual(self.preview(old)["quality_warnings"], [])
        self.store(old)
        self.assertEqual(self.items()["00000"]["on_hand"], 100)
        for name, rows in (("duplicate.csv", [("00000", 100), ("00000", 101)]),
                           ("negative.csv", [("00000", -1)]),
                           ("blank.csv", [("00000", "")])):
            bad = self.file(name, rows)
            self.fx.call("inventory-preview", bad, status=400)
            self.fx.call("inventory-save", {**bad, "previous": 2, "quality_acknowledged": True,
                        "quality_receipt": "0"*64}, status=400)

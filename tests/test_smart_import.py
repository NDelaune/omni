import base64
import unittest

import app
from extract import extract
import test_workspace

# Do not subclass the fixture: only count the smart-import tests here.
class SmartImport(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.sid = self.fx.call("inventory-store", {"name": "Practice shop"})["id"]

    def source(self, name, headers, rows):
        raw = (headers + "\n" + rows + "\n").encode()
        table = extract(name, raw)[0]
        head = self.fx.call("import", {
            "name": name, "data": base64.b64encode(raw).decode(),
            "base": None, "config": app.defaults(table, "reference"),
        })["version"]
        sid = next(s["id"] for s in self.fx.call("workspace")["sources"] if s["name"] == name)
        return sid, head

    def describe(self, source, store=None):
        return self.fx.call("inventory-source", {"store": self.sid if store is None else store,
                                                "source": source})

    def test_ambiguous_and_missing_headings_are_not_guessed(self):
        source, head = self.source("ambiguous.csv", "SKU,Item code,Notes", "00007,00008,unknown")
        d = self.describe(source)
        self.assertEqual(d["layout"], "new")
        self.assertEqual(d["column_candidates"]["sku"], [0, 1])
        self.assertEqual(d["column_candidates"]["quantity"], [])
        self.assertIsNone(d["suggested"]["sku"])
        self.assertIsNone(d["suggested"]["quantity"])
        self.fx.call("inventory-preview", {"store": self.sid, "source": source,
                     "version": head, "counted_on": "2026-10-01",
                     "columns": d["suggested"]}, status=400)

    def test_review_does_not_save_and_saved_layout_is_store_scoped(self):
        source, head = self.source("first.csv", "SKU,Quantity", "00007,5")
        d = self.describe(source)
        self.assertEqual(d["suggested"]["sku"], 0)
        body = {"store": self.sid, "source": source, "version": head,
                "counted_on": "2026-10-01", "columns": d["suggested"],
                "remember_mapping": True}
        pre = self.fx.call("inventory-preview", body)
        self.assertEqual(pre["sample"][0]["sku"], "00007")
        self.assertFalse(self.describe(source)["saved_mapping"])
        self.fx.call("inventory-save", {**body, "previous": pre["previous"]})
        new, _ = self.source("reordered.csv", "Quantity,SKU", "8,00007")
        self.assertEqual(self.describe(new)["suggested"]["sku"], 1)
        self.assertEqual(self.describe(new)["layout"], "matched")
        other = self.fx.call("inventory-store", {"name": "Another shop"})["id"]
        self.assertEqual(self.describe(new, other)["layout"], "new")
        changed, _ = self.source("changed.csv", "Item code,Quantity", "00007,9")
        d = self.describe(changed)
        self.assertEqual(d["layout"], "changed")
        self.assertFalse(d["saved_mapping"])
        self.assertIsNone(d["suggested"]["sku"])
        self.assertIsNone(d["suggested"]["quantity"])

    def test_plain_field_error_for_invalid_quantity(self):
        source, head = self.source("invalid.csv", "SKU,Quantity", "00007,-1")
        body = {"store": self.sid, "source": source, "version": head,
                "counted_on": "2026-10-01", "columns": self.describe(source)["suggested"]}
        error = self.fx.call("inventory-preview", body, status=400)["error"]
        self.assertIn("Quantity must be a whole number", error)
        self.assertIn("Row 2", error)

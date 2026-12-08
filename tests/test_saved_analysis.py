import base64
import unittest

import app
from extract import extract
import test_workspace


class SavedAnalyses(unittest.TestCase):
    def setUp(self):
        self.workspace = test_workspace.Workspace()
        self.workspace.setUp()
        self.addCleanup(self.workspace.doCleanups)
        self.call = self.workspace.call

    def publish(self, rows, base=None):
        name = "synthetic-inventory.csv"
        table = extract(name, rows)[0]
        self.call(
            "import",
            {
                "name": name,
                "base": base,
                "data": base64.b64encode(rows).decode(),
                "config": app.defaults(table, "reference"),
            },
        )
        return self.call("workspace")["sources"][0]

    def definition(self, source, **overrides):
        return {
            "name": "Synthetic inventory",
            "id": source["id"],
            "version": source["version"],
            "group": 0,
            "column": 1,
            "measure": 2,
            "query": "keep",
            **overrides,
        }

    def test_reopens_definition_and_recalculates_using_latest_sources(self):
        source = self.publish(
            b"item,warehouse,quantity,note\nA,East,1.25,keep\nA,East,90,skip\n"
        )
        self.call("analysis-save", self.definition(source))
        self.assertEqual(
            self.call("workspace")["analyses"],
            [{"name": "Synthetic inventory", "source_id": source["id"], "source": source["name"]}],
        )
        before = self.call("analysis-run", {"name": "Synthetic inventory"})
        self.assertEqual(before["rows"][0]["total"], "1.25")
        self.assertEqual(before["labels"], {"group": "item", "column": "warehouse", "measure": "quantity"})

        revision = self.publish(
            b"item,warehouse,quantity,note\nA,East,2.25,keep\nA,East,3,keep\n",
            source["version"],
        )
        self.workspace.api = app.Application(self.workspace.db, "http://localhost")
        after = self.call("analysis-run", {"name": "Synthetic inventory"})
        self.assertEqual(after["settings"], before["settings"])
        self.assertEqual(after["version"], revision["version"])
        self.assertNotEqual(after["version"], before["version"])
        self.assertEqual(after["rows"], [{
            "group": "A", "column": "East", "count": 2, "total": "5.25",
            "locations": ["Row 2", "Row 3"],
        }])

    def test_save_guards_and_layout_change(self):
        source = self.publish(b"item,warehouse,quantity,note\nA,East,1,keep\n")
        for invalid in (
            {"group": True}, {"measure": 4}, {"query": "x" * 201},
            {"version": "old"}, {"name": " "}, {"name": "name\nsecond"},
        ):
            self.call("analysis-save", self.definition(source, **invalid), status=400)
        self.assertEqual(self.call("workspace")["analyses"], [])
        self.call("analysis-save", self.definition(source))
        self.call("analysis-save", self.definition(source), status=400)
        self.publish(
            b"item,quantity,warehouse,note\nA,5,East,keep\n",
            source["version"],
        )
        bad = self.call("analysis-run", {"name": "Synthetic inventory"}, status=400)
        self.assertIn("layout changed", bad["error"])

    def test_grant_boundaries_and_revocation_apply_on_each_run(self):
        w = self.workspace
        source = self.publish(b"item,warehouse,quantity,note\nA,East,1,keep\n")
        self.call("analysis-save", self.definition(source, name="Owner analysis"))
        self.call("analysis-save", self.definition(source), key=w.reader, status=403)
        self.call("grant", {"id": source["id"], "user": "reader"})
        self.call("accept", {"id": source["id"]}, key=w.reader)
        self.call("analysis-save", self.definition(source), key=w.reader)
        for key in (w.owner, w.outsider):
            self.call("analysis-run", {"name": "Synthetic inventory"}, key=key, status=404)
            self.assertNotIn(
                "Synthetic inventory", [a["name"] for a in self.call("workspace", key=key)["analyses"]]
            )
        self.assertTrue(self.call("analysis-run", {"name": "Synthetic inventory"}, key=w.reader)["rows"])
        self.call("revoke", {"id": source["id"], "user": "reader"})
        self.assertEqual(self.call("workspace", key=w.reader)["analyses"], [])
        self.call("analysis-run", {"name": "Synthetic inventory"}, key=w.reader, status=403)
        self.call("analysis-delete", {"name": "Synthetic inventory"}, key=w.reader)
        self.call("analysis-run", {"name": "Synthetic inventory"}, key=w.reader, status=404)
        self.call("delete", {"id": source["id"]})
        self.call("analysis-run", {"name": "Owner analysis"}, status=404)

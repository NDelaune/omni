"""Exercise the assistant against the real SQLite and domain engines."""
import contextlib
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import inventory
import store
import work_assistant as assistant


class WorkAssistant(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "workspace.db"
        store.initialize(self.path)
        self.db = store.connect(self.path)
        self.addCleanup(self.db.close)
        self.owner = ("acme", "owner")
        self.reader = ("acme", "reader")
        self.outsider = ("other", "owner")
        for who in (self.owner, self.reader, self.outsider):
            store.issue(self.db, *who)
        self.db.commit()

    def proposal(self, who=None, template="daily"):
        with self.db:
            return assistant.propose(self.db, who or self.owner, {"template": template})

    def decide(self, job, who=None, decision="approve"):
        with self.db:
            return assistant.decide(self.db, who or self.owner, {"id": job["id"], "decision": decision})

    def publish(self, data=b"sku,qty\nABC,10", base=None):
        table = {"name": "CSV", "hidden": False, "rows": [
            {"values": ["sku", "qty"], "excluded": ""},
            {"values": ["ABC", "10"], "excluded": ""}]}
        cfg = {"role": "reference", "table": "CSV", "header": 0, "end": 2,
               "columns": {}}
        with self.db:
            return store.publish(self.db, self.owner, "reference.csv", data, [table], cfg, base)

    def test_daily_is_read_only_and_audited(self):
        self.publish()
        with self.db:
            inventory.create_store(self.db, self.owner, "North")
        job = self.proposal()
        self.assertEqual(job["status"], "pending")
        self.assertNotIn("sections", job)
        result = self.decide(job)
        self.assertEqual(result["status"], "completed")
        self.assertEqual([s["step"] for s in result["sections"]],
                         ["catalog", "reconciliation", "inventory"])
        self.assertEqual(result["sections"][0]["metrics"]["Reference imports"], 1)
        self.assertEqual(result["sections"][2]["metrics"]["Assigned stores"], 1)
        history = assistant.board(self.db, self.owner)["jobs"]
        self.assertEqual(history[0]["status"], "completed")
        self.assertNotIn("sections", history[0])
        stored = dict(self.db.execute("SELECT * FROM work_jobs").fetchone())
        self.assertNotIn("ABC", str(stored))
        self.assertEqual(len(stored["fingerprint"]), 64)
        actions = [r[0] for r in self.db.execute("SELECT action FROM audit")]
        self.assertIn("work-assistant-proposed", actions)
        self.assertIn("work-assistant-completed", actions)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sources").fetchone()[0], 1)

    def test_owner_and_tenant_isolation(self):
        job = self.proposal(template="catalog")
        for who in (self.reader, self.outsider):
            self.assertFalse(assistant.board(self.db, who)["jobs"])
            with self.assertRaises(PermissionError):
                self.decide(job, who)
        self.assertEqual(self.decide(job)["status"], "completed")

    def test_deny_and_completed_work_cannot_be_replayed(self):
        job = self.proposal()
        self.assertEqual(self.decide(job, decision="deny")["status"], "denied")
        with self.assertRaises(ValueError):
            self.decide(job)
        other = self.proposal()
        self.decide(other)
        with self.assertRaises(ValueError):
            self.decide(other)

    def test_version_change_requires_fresh_review(self):
        version = self.publish()
        job = self.proposal(template="catalog")
        self.publish(data=b"sku,qty\nABC,11", base=version)
        result = self.decide(job)
        self.assertEqual(result["status"], "stale")
        self.assertNotIn("sections", result)
        self.assertEqual(self.decide(self.proposal(template="catalog"))["status"], "completed")

    def test_source_revocation_requires_fresh_review(self):
        self.publish()
        sid = store.sources(self.db, self.owner)[0]["id"]
        with self.db:
            self.db.execute("INSERT INTO grants(source,user,accepted) VALUES(?,?,1)", (sid, self.reader[1]))
        job = self.proposal(self.reader, "catalog")
        with self.db:
            self.db.execute("DELETE FROM grants WHERE source=? AND user=?", (sid, self.reader[1]))
        self.assertEqual(self.decide(job, self.reader)["status"], "stale")
        fresh = self.decide(self.proposal(self.reader, "catalog"), self.reader)
        self.assertEqual(fresh["sections"][0]["metrics"]["Accessible sources"], 0)

    def test_inventory_scope_revocation(self):
        with self.db:
            site = inventory.create_store(self.db, self.owner, "North")
            inventory.set_store_access(self.db, self.owner, site["id"], self.reader[1], "manager")
        job = self.proposal(self.reader, "inventory")
        outside = self.decide(self.proposal(self.outsider, "inventory"), self.outsider)
        self.assertEqual(outside["sections"][0]["metrics"]["Assigned stores"], 0)
        with self.db:
            inventory.set_store_access(self.db, self.owner, site["id"], self.reader[1], None)
        self.assertEqual(self.decide(job, self.reader)["status"], "stale")

    def test_reject_unlisted_tools_and_malformed_requests(self):
        for body in ({"template": "shell"}, {"template": "daily", "command": "anything"},
                     {"template": []}, {}, None):
            with self.assertRaises(ValueError):
                assistant.propose(self.db, self.owner, body)
        job = self.proposal()
        for body in ({"id": True, "decision": "approve"}, {"id": job["id"], "decision": "run"},
                     {"id": job["id"], "decision": "approve", "command": "anything"}):
            with self.assertRaises(ValueError):
                assistant.decide(self.db, self.owner, body)
        self.assertEqual(self.decide(job)["status"], "completed")

    def test_pending_limit_and_persistence(self):
        jobs = [self.proposal(template="catalog") for _ in range(assistant.MAX_PENDING)]
        with self.assertRaises(ValueError):
            self.proposal(template="catalog")
        store.initialize(self.path)
        with contextlib.closing(store.connect(self.path)) as reopened:
            self.assertEqual(len(assistant.board(reopened, self.owner)["jobs"]), assistant.MAX_PENDING)
        self.decide(jobs[0], decision="deny")
        self.assertEqual(self.proposal(template="catalog")["status"], "pending")

    def test_populated_review_matches_business_engines(self):
        def publish_table(name, role, headers, records, **config):
            rows = [{"values": row, "excluded": "", "location": str(i), "formulas": {}}
                    for i, row in enumerate([headers, *records], 1)]
            mapping = {h: i for i, h in enumerate(headers)} if role != "reference" else {}
            table = {"name": "CSV", "hidden": False, "rows": rows}
            cfg = {"role": role, "table": "CSV", "header": 0, "end": len(rows),
                   "columns": mapping, **config}
            raw = "\n".join(",".join(row["values"]) for row in rows).encode()
            version = store.publish(self.db, self.owner, name, raw, [table], cfg, None)
            return store.head(self.db, self.owner, name)["id"], version

        with self.db:
            headers = ["supplier", "po", "line", "sku", "quantity", "unit"]
            publish_table("orders.csv", "orders", headers,
                          [["Vendor", "PO1", "1", "ABC", "10", "each"]])
            publish_table("receipts.csv", "receipts", headers + ["event"],
                          [["Vendor", "PO1", "1", "ABC", "6", "each", "R1"]], complete=True)
            site = inventory.create_store(self.db, self.owner, "North")
            source, version = publish_table("counts.csv", "reference",
                                            ["sku", "quantity", "reorder_at"],
                                            [["ABC", "0", "3"], ["DEF", "2", "3"], ["GHI", "10", "3"]])
            body = {"store": site["id"], "source": source, "version": version,
                    "counted_on": (date.today() - timedelta(days=8)).isoformat(),
                    "columns": {"sku": 0, "quantity": 1, "name": None, "reorder_at": 2}}
            prev = inventory.preview(self.db, self.owner, body)
            inventory.save(self.db, self.owner, {**body, "previous": prev["previous"]}, store.now())
        result = self.decide(self.proposal())["sections"]
        self.assertEqual(result[0]["metrics"]["Accessible sources"], 3)
        self.assertEqual(result[1]["metrics"]["Order lines"], 1)
        self.assertEqual(result[1]["metrics"]["Short"], 1)
        self.assertEqual(result[1]["metrics"]["Receipt coverage confirmed"], "Yes")
        self.assertEqual(result[2]["metrics"]["Items reviewed"], 3)
        self.assertEqual(result[2]["metrics"]["Out of stock"], 1)
        self.assertEqual(result[2]["metrics"]["Low stock"], 1)
        self.assertEqual(result[2]["metrics"]["Overdue counts"], 3)
        job = self.proposal(template="inventory")
        with self.db:
            new_body = {**body, "counted_on": date.today().isoformat()}
            prev = inventory.preview(self.db, self.owner, new_body)
            inventory.save(self.db, self.owner, {**new_body, "previous": prev["previous"]}, store.now())
        self.assertEqual(self.decide(job)["status"], "stale")


if __name__ == "__main__":
    unittest.main()

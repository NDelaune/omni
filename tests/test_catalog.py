import base64
import contextlib
import importlib
import json
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

import app
import store
from extract import extract

workspace = importlib.import_module("test_workspace")
ROOT = Path(__file__).resolve().parents[1]


class Catalog(unittest.TestCase):
    def setUp(self):
        self.fx = workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def upload(self, name, raw, meta=None, base=None, status=200):
        fields = extract(name, raw)
        return self.fx.call("import", {
            "name": name, "base": base, "data": base64.b64encode(raw).decode("ascii"),
            "config": app.defaults(fields[0], "reference"),
            **({"catalog": meta} if meta is not None else {}),
        }, status=status)

    def test_mixed_inputs_are_cataloged_without_purchasing_mapping(self):
        qbytes = b"category,quantity\nSynthetic Quick export,4\n"
        meta = {"origin": "aws-quick", "collection": "Month close", "tags": ["October", "october", "North"]}
        self.upload("quick-report.csv", qbytes, meta)
        book = (ROOT / "examples/warehouse-receiving.xlsx").read_bytes()
        self.upload("inventory.xlsx", book)
        directory = Path(self.fx.temp.name)
        src = directory / "synthetic-db.sqlite"
        with contextlib.closing(sqlite3.connect(src)) as conn, conn:
            conn.execute("CREATE TABLE inventory(sku TEXT, units INTEGER)")
            conn.execute("INSERT INTO inventory VALUES ('00007', 8)")
            conn.execute("CREATE VIEW approved_inventory AS SELECT sku, units FROM inventory")
        manifest = directory / "manifest.json"
        manifest.write_text(json.dumps({
            "driver": "sqlite", "database": str(src), "view": "approved_inventory",
            "key": "sku", "role": "reference", "company": "acme", "owner": "owner",
            "snapshot": "approved-view.csv",
        }), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "sql_snapshot.py"), str(manifest),
                              "--db", str(self.fx.db)], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        state = self.fx.call("workspace")
        sources = {s["name"]: s for s in state["sources"]}
        self.assertEqual([sources[n]["catalog"]["origin"] for n in
                          ("quick-report.csv", "inventory.xlsx", "approved-view.csv")],
                         ["aws-quick", "excel", "sql"])
        self.assertEqual(sources["quick-report.csv"]["catalog"]["tags"], ["October", "North"])
        self.assertEqual(sources["quick-report.csv"]["catalog"]["collection"], "Month close")
        self.assertEqual(state["report"]["lines"], [])
        sid = sources["approved-view.csv"]["id"]
        table = self.fx.call(f"source/{sid}")["tables"][0]
        self.assertEqual(table["rows"][1]["location"], "approved_inventory.sku=00007")

    def test_version_history_and_private_filing_follow_grants(self):
        raw = b"sku,units\n00007,8\n"
        first = self.upload("sales.csv", raw)["version"]
        sid = self.fx.call("workspace")["sources"][0]["id"]
        entry = {"origin": "aws-quick", "collection": "Owner filing", "tags": ["old"]}
        self.fx.call("catalog-entry", {"id": sid, "catalog": entry})
        second = self.upload("sales.csv", raw.replace(b",8", b",9"), base=first)["version"]
        owner = self.fx.call("workspace")["sources"][0]
        self.assertEqual(owner["catalog"], entry)
        self.assertEqual(owner["version"], second)
        history = self.fx.call(f"catalog-history/{sid}")["versions"]
        self.assertEqual([(i["version"], i["active"]) for i in history], [(second, True), (first, False)])
        self.assertEqual(self.fx.call(f"source/{sid}/original/{first}"), raw)
        self.fx.call("grant", {"id": sid, "user": "reader"})
        self.fx.call("accept", {"id": sid}, key=self.fx.reader)
        reader = self.fx.call("workspace", key=self.fx.reader)["sources"][0]
        self.assertEqual(reader["catalog"]["collection"], "")
        self.fx.call("catalog-entry", {
            "id": sid, "catalog": {**entry, "collection": "Reader filing"},
        }, key=self.fx.reader)
        self.assertEqual(self.fx.call("workspace")["sources"][0]["catalog"], entry)
        self.assertEqual(len(self.fx.call(f"catalog-history/{sid}", key=self.fx.reader)["versions"]), 2)
        self.fx.call("revoke", {"id": sid, "user": "reader"})
        self.assertEqual(self.fx.call("workspace", key=self.fx.reader)["sources"], [])
        self.fx.call(f"catalog-history/{sid}", key=self.fx.reader, status=403)
        self.fx.call("catalog-entry", {"id": sid, "catalog": entry}, key=self.fx.outsider, status=403)
        self.fx.call("delete", {"id": sid})
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM catalog_entries").fetchone()[0], 0)

    def test_bad_catalog_data_is_rejected_before_publishing(self):
        self.upload("not-published.csv", b"sku,units\n00007,8\n",
                    {"origin": "unknown", "collection": "", "tags": []}, status=400)
        self.assertEqual(self.fx.call("workspace")["sources"], [])

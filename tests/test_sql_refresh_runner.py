import contextlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import store
from scripts import sql_refresh_runner as runner

ROOT = Path(__file__).resolve().parents[1]


class SqlRefresh(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        self.db, self.source, self.state, self.manifest = (
            root / n for n in ("workspace.sqlite3", "supply.sqlite3", "state.sqlite3", "approved.json")
        )
        store.initialize(self.db)
        self.who = ("Demo Company", "buyer")
        with contextlib.closing(store.connect(self.db)) as db, db:
            store.issue(db, *self.who)
        with contextlib.closing(sqlite3.connect(self.source)) as db, db:
            db.execute("CREATE TABLE items(sku TEXT PRIMARY KEY, count INTEGER)")
            db.execute("INSERT INTO items VALUES('00037', 8)")
            db.execute("CREATE VIEW approved_items AS SELECT * FROM items")
        self.manifest.write_text(json.dumps(dict(
            driver="sqlite", database=self.source.name, view="approved_items", key="sku",
            company=self.who[0], owner=self.who[1], snapshot="source.csv", role="reference"
        )), encoding="utf-8")

    def tick(self, now):
        return runner.run_due(self.manifest, self.db, self.state, 5, lambda: now)

    def snapshot(self):
        with contextlib.closing(store.connect(self.db)) as db:
            return store.sources(db, self.who)[0]

    def test_due_changed_then_failure_preserves_latest_snapshot(self):
        self.assertEqual(self.tick(1000)["status"], "refreshed")
        first = self.snapshot()
        with contextlib.closing(sqlite3.connect(self.source)) as db, db:
            db.execute("UPDATE items SET count=4")
        self.assertEqual(self.tick(1200)["status"], "not_due")
        self.assertEqual(self.snapshot()["version"], first["version"])
        self.assertEqual(self.tick(1300)["status"], "refreshed")
        second = self.snapshot()
        self.assertNotEqual(first["version"], second["version"])
        self.assertEqual(second["tables"][0]["rows"][1]["values"], ["00037", "4"])
        self.assertEqual(self.tick(1600)["status"], "unchanged")
        with contextlib.closing(sqlite3.connect(self.source)) as db, db:
            db.execute("DROP VIEW approved_items")
        failed = self.tick(1900)
        self.assertEqual((failed["status"], failed["last_success"]), ("failed", 1600))
        preserved = self.snapshot()
        self.assertEqual(preserved["version"], second["version"])
        self.assertIn("SQL read failed", preserved["warning"])

    def test_concurrent_runner_defers_and_cannot_touch_source(self):
        with contextlib.closing(sqlite3.connect(self.state)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.tick(1000), {"status": "busy"})
        with self.assertRaises(ValueError):
            runner.run_due(self.manifest, self.db, self.source, 5, lambda: 1000)
        with contextlib.closing(store.connect(self.db)) as db:
            self.assertEqual(store.sources(db, self.who), [])

    def test_command_reports_status_without_records_or_path(self):
        res = subprocess.run([
            sys.executable, str(ROOT / "scripts/sql_refresh_runner.py"), "--manifest", str(self.manifest),
            "--db", str(self.db), "--state", str(self.state), "--interval-minutes", "5",
        ], capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(json.loads(res.stdout)["status"], "refreshed")
        self.assertNotIn("00037", res.stdout)
        self.assertNotIn(str(self.source), res.stdout)

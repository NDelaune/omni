import contextlib
import importlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

import store

workspace = importlib.import_module("test_workspace")


class KeyLifecycle(unittest.TestCase):
    def test_expired_and_revoked_keys_cannot_use_application(self):
        fixture = workspace.Workspace()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.call("workspace")
        with contextlib.closing(store.connect(fixture.db)) as db, db:
            current = store.issue(db, "acme", "owner", ttl_days=1)
            db.execute("UPDATE account_key_state SET expires_at=? WHERE tenant=? AND user=?",
                       ("2000-01-01T00:00:00+00:00", "acme", "owner"))
        fixture.call("workspace", key=fixture.owner, status=403)  # Rotated.
        fixture.call("workspace", key=current, status=403)  # Expired.
        with contextlib.closing(store.connect(fixture.db)) as db, db:
            current = store.issue(db, "acme", "owner", ttl_days=1)
        fixture.call("workspace", key=current)
        with contextlib.closing(store.connect(fixture.db)) as db, db:
            self.assertTrue(store.revoke_key(db, "acme", "owner"))
            self.assertFalse(store.revoke_key(db, "acme", "unknown"))
            self.assertIsNotNone(db.execute("SELECT 1 FROM accounts WHERE user='owner'").fetchone())
        fixture.call("workspace", key=current, status=403)
        fixture.call("workspace", key=fixture.reader)  # Another account unchanged.

    def test_additive_upgrade_retains_legacy_key_until_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "workspace.db"
            original = "a-fake-key-for-a-local-compatibility-fixture"
            with contextlib.closing(sqlite3.connect(db_path)) as db, db:
                db.execute("CREATE TABLE accounts(tenant TEXT,user TEXT,token TEXT UNIQUE,PRIMARY KEY(tenant,user))")
                db.execute("INSERT INTO accounts VALUES(?,?,?)", ("Test", "owner", store.digest(original.encode())))
            store.initialize(db_path)
            store.initialize(db_path)
            with contextlib.closing(store.connect(db_path)) as db, db:
                self.assertEqual(tuple(store.authenticate(db, original)), ("Test", "owner"))
                replacement = store.issue(db, "Test", "owner", ttl_days=30)
                self.assertIsNone(store.authenticate(db, original))
                self.assertEqual(tuple(store.authenticate(db, replacement)), ("Test", "owner"))

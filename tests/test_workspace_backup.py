from contextlib import closing
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest

from extract import extract
from scripts.workspace_backup import copy_workspace
import store


class WorkspaceBackup(unittest.TestCase):
    def test_restores_committed_data_and_grants_from_an_open_wal_workspace(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            live, backup, restored = (root / n for n in ("live.db", "backup.db", "restore.db"))
            owner, reader = ("Sample company", "owner"), ("Sample company", "reviewer")
            store.initialize(live)
            db = store.connect(live)
            try:
                token = store.issue(db, *reader)
                raw = b"header\nsynthetic text\n"
                tables = extract("sample.csv", raw)
                cfg = dict(role="reference", table=tables[0]["name"], header=0,
                           end=2, columns={})
                version = store.publish(db, owner, "sample.csv", raw, tables, cfg, None)
                source_id = store.sources(db, owner)[0]["id"]
                db.execute("INSERT INTO grants VALUES (?,?,1)", (source_id, reader[1]))
                store.audit(db, owner, "synthetic-backup-test", source_id)
                db.commit()
                self.assertTrue(Path(str(live) + "-wal").exists())
                copy_workspace(live, backup)
                copy_workspace(backup, restored)
                self.assertFalse(Path(str(backup) + "-wal").exists())
                if os.name == "posix":
                    self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
                    self.assertEqual(stat.S_IMODE(restored.stat().st_mode), 0o600)
                saved = store.connect(restored)
                try:
                    self.assertEqual(store.sources(saved, reader)[0]["version"], version)
                    self.assertEqual(store.sources(saved, ("Other company", reader[1])), [])
                    self.assertEqual(saved.execute("SELECT original FROM revisions").fetchone()[0], raw)
                    self.assertEqual(saved.execute("SELECT token FROM accounts").fetchone()[0],
                                     store.digest(token.encode()))
                    self.assertEqual(saved.execute("SELECT action FROM audit ORDER BY rowid DESC").fetchone()[0],
                                     "synthetic-backup-test")
                finally:
                    saved.close()
            finally:
                db.close()

    def test_rejects_non_omni_files_and_existing_destinations(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            unrelated, live, dest = (root / n for n in ("other.db", "live.db", "target.db"))
            with closing(sqlite3.connect(unrelated)) as db, db:
                db.execute("CREATE TABLE unrelated (x)")
            with self.assertRaisesRegex(ValueError, "expected Omni"):
                copy_workspace(unrelated, dest)
            self.assertFalse(dest.exists())
            store.initialize(live)
            dest.write_bytes(b"untouched")
            with self.assertRaises(FileExistsError):
                copy_workspace(live, dest)
            self.assertEqual(dest.read_bytes(), b"untouched")
            dest.unlink()
            Path(str(dest) + "-wal").touch()
            with self.assertRaises(FileExistsError):
                copy_workspace(live, dest)
            self.assertFalse(dest.exists())

    def test_cli_refuses_corrupt_backup_without_publishing_a_destination(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            backup = root / "bad.db"
            backup.write_bytes(b"not a database")
            dest = root / "restore.db"
            proc = subprocess.run(
                [sys.executable, "scripts/workspace_backup.py", "restore", str(backup), str(dest)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("Omni restore failed", proc.stderr)
            self.assertFalse(dest.exists())
            self.assertEqual(list(root.iterdir()), [backup])

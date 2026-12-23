from contextlib import closing, redirect_stdout
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import app
from extract import extract
from scripts import encrypted_backup as recovery
import store


PHRASE = "fictional-test-passphrase-2026-only"
SECOND = "different-fictional-test-passphrase"


class EncryptedBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.live = self.root / "live.sqlite3"
        store.initialize(self.live)
        self.owner = ("Fictional company", "owner")
        self.reader = ("Fictional company", "reader")
        self.outsider = ("Another fictional company", "owner")
        self.raw = b"header\nSYNTHETIC-BACKUP-MARKER-00042\n"
        self.db = store.connect(self.live)
        self.addCleanup(self.db.close)
        with self.db:
            self.old_owner = store.issue(self.db, *self.owner)
            self.old_reader = store.issue(self.db, *self.reader, ttl_days=30)
            self.old_outsider = store.issue(self.db, *self.outsider)
            tables = extract("test.csv", self.raw)
            cfg = dict(role="reference", table=tables[0]["name"], header=0, end=2, columns={})
            self.version = store.publish(self.db, self.owner, "test.csv", self.raw, tables, cfg, None)
            self.sid = store.sources(self.db, self.owner)[0]["id"]
            self.db.execute("INSERT INTO grants VALUES(?,?,1)", (self.sid, self.reader[1]))
        self.encrypted = self.root / "backup.omni-backup"

    def test_wal_backup_verify_restore_preserves_records_and_revokes_every_key(self):
        self.assertTrue(Path(str(self.live) + "-wal").exists())
        recovery.backup(self.live, self.encrypted, PHRASE)
        recovery.verify(self.encrypted, PHRASE)
        encrypted_bytes = self.encrypted.read_bytes()
        self.assertTrue(encrypted_bytes.startswith(recovery.MAGIC))
        self.assertNotIn(self.raw, encrypted_bytes)
        self.assertNotIn(b"SQLite format 3", encrypted_bytes)
        self.assertNotIn(self.old_owner.encode(), encrypted_bytes)
        # Revoke and rotate AFTER backup; restoration must still not revive prior tokens.
        with self.db:
            store.revoke_key(self.db, *self.reader)
            new_owner = store.issue(self.db, *self.owner)
        restored = self.root / "restore.sqlite3"
        self.assertEqual(recovery.restore(self.encrypted, restored, PHRASE), 3)
        self.assertFalse(Path(str(restored) + "-wal").exists())
        with closing(store.connect(restored)) as db:
            for token in (self.old_owner, self.old_reader, self.old_outsider, new_owner):
                self.assertIsNone(store.authenticate(db, token))
                self.assertIsNone(store.authenticate(db, token, require_expiry=True))
                self.assertFalse(db.execute("SELECT 1 FROM accounts WHERE token=?",
                                            (store.digest(token.encode()),)).fetchone())
            self.assertEqual(store.key_status(db)["revoked"], 3)
            self.assertEqual(store.sources(db, self.owner)[0]["version"], self.version)
            self.assertEqual(store.sources(db, self.reader)[0]["version"], self.version)
            self.assertEqual(db.execute("SELECT original FROM revisions").fetchone()[0], self.raw)
            self.assertEqual(db.execute("SELECT count(*) FROM audit WHERE action='restore-key-revoked'").fetchone()[0], 3)
            with db:
                fresh = store.issue(db, *self.owner, ttl_days=30)
            self.assertEqual(tuple(store.authenticate(db, fresh)), self.owner)
        # Exercise application entry as well as direct checks: protected routes are
        # denied to the old owner and readable only under the newly issued key.
        api = app.Application(restored, "http://127.0.0.1:8779")
        # Authorization request mapping without real network, using app's actual WSGI contract.
        def call(token):
            result = []
            env = {"HTTP_HOST": "127.0.0.1:8779", "HTTP_AUTHORIZATION": "Bearer "+token,
                   "PATH_INFO": "/api/workspace", "REQUEST_METHOD": "GET"}
            body = b"".join(api(env, lambda status, headers: result.append(status)))
            return result[0], body
        self.assertTrue(call(self.old_owner)[0].startswith("403"))
        self.assertTrue(call(fresh)[0].startswith("200"))
        self.assertIsNotNone(store.authenticate(self.db, new_owner))

    def test_authentication_wrong_password_tamper_and_truncation_leave_no_destination(self):
        recovery.backup(self.live, self.encrypted, PHRASE)
        blob = self.encrypted.read_bytes()
        dest = self.root / "never-created.sqlite3"
        with self.assertRaisesRegex(ValueError, "authentication failed"):
            recovery.restore(self.encrypted, dest, SECOND)
        self.assertFalse(dest.exists())
        # Salt, nonce, ciphertext and tag changes must all be authenticated.
        for index in (len(recovery.MAGIC), recovery.HEADER_LEN-1, recovery.HEADER_LEN, len(blob)-1):
            modified = bytearray(blob)
            modified[index] ^= 1
            bad = self.root / "changed.omni-backup"
            bad.write_bytes(modified)
            with self.assertRaisesRegex(ValueError, "authentication failed"):
                recovery.restore(bad, dest, PHRASE)
            self.assertFalse(dest.exists())
        bad.write_bytes(blob[:-10])
        with self.assertRaises(ValueError):
            recovery.restore(bad, dest, PHRASE)
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.root.glob(".omni-encrypted-*")))

    def test_unique_randomized_backup_and_no_overwrite(self):
        second = self.root / "second.omni-backup"
        recovery.backup(self.live, self.encrypted, PHRASE)
        recovery.backup(self.live, second, PHRASE)
        self.assertNotEqual(self.encrypted.read_bytes(), second.read_bytes())
        original = self.encrypted.read_bytes()
        with self.assertRaises(FileExistsError):
            recovery.backup(self.live, self.encrypted, PHRASE)
        self.assertEqual(self.encrypted.read_bytes(), original)
        dest = self.root / "protected.sqlite3"
        dest.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            recovery.restore(self.encrypted, dest, PHRASE)
        self.assertEqual(dest.read_bytes(), b"existing")
        dest.unlink()
        side = Path(str(dest)+"-wal")
        side.touch()
        with self.assertRaises(FileExistsError):
            recovery.restore(self.encrypted, dest, PHRASE)
        self.assertFalse(dest.exists())

    def test_legacy_accounts_without_key_state_are_revoked(self):
        with self.db:
            self.db.execute("DROP TABLE account_key_state")
        recovery.backup(self.live, self.encrypted, PHRASE)
        dest = self.root / "legacy.sqlite3"
        recovery.restore(self.encrypted, dest, PHRASE)
        with closing(store.connect(dest)) as db:
            self.assertIsNone(store.authenticate(db, self.old_owner))
            self.assertEqual(store.key_status(db)["revoked"], 3)

    def test_limits_and_non_workspaces_fail_closed(self):
        unrelated = self.root / "unrelated.sqlite3"
        with closing(sqlite3.connect(unrelated)) as db:
            db.execute("CREATE TABLE other(x)")
        with self.assertRaisesRegex(ValueError, "expected Omni"):
            recovery.backup(unrelated, self.encrypted, PHRASE)
        self.assertFalse(self.encrypted.exists())
        with patch.object(recovery, "MAX_DB_BYTES", 512):
            with self.assertRaisesRegex(ValueError, "limit"):
                recovery.backup(self.live, self.encrypted, PHRASE)
        self.assertFalse(self.encrypted.exists())
        with self.assertRaisesRegex(ValueError, "at least 16"):
            recovery.backup(self.live, self.encrypted, "short")
        self.assertFalse(self.encrypted.exists())

    def test_cli_hidden_prompt_entry_and_confirmation(self):
        dest = self.root / "cli.sqlite3"
        # Call the real CLI entry point but inject fictional prompts in tests;
        # public CLI has no option to pass a secret on the command line.
        with patch.object(recovery.getpass, "getpass", side_effect=[PHRASE, SECOND]):
            with self.assertRaises(SystemExit):
                recovery.main(["backup", str(self.live), str(self.encrypted)])
        self.assertFalse(self.encrypted.exists())
        stdout = io.StringIO()
        with redirect_stdout(stdout), patch.object(recovery.getpass, "getpass", side_effect=[PHRASE, PHRASE]):
            recovery.main(["backup", str(self.live), str(self.encrypted)])
        with redirect_stdout(stdout), patch.object(recovery.getpass, "getpass", return_value=PHRASE):
            recovery.main(["verify", str(self.encrypted)])
            recovery.main(["restore", str(self.encrypted), str(dest), "--offline"])
        self.assertTrue(dest.is_file())
        self.assertNotIn(PHRASE, stdout.getvalue())
        self.assertIn("3 saved account keys invalidated", stdout.getvalue())
        with self.assertRaises(SystemExit):
            recovery.main(["restore", str(self.encrypted), str(dest)])

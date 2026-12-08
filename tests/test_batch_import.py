import base64
import contextlib
import tempfile
import unittest
from pathlib import Path

import app
import batch_import
import store
from extract import extract


class BatchImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "workspace.sqlite3"
        store.initialize(self.path)
        self.owner = ("acme", "owner")

    def publish(self, data, name="sample.csv", *, parser=extract, **extra):
        with contextlib.closing(store.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return batch_import.publish_one(
                db, self.owner,
                {"name": name, "data": base64.b64encode(data).decode(), **extra},
                parse_file=parser, default_config=app.defaults, normalize_name=app.safe_name,
            )

    def test_independent_files_accept_reference_and_keep_original_bytes(self):
        raw = b"id,qty\n0007,2\n"
        one = self.publish(raw, catalog={
            "origin": "aws-quick", "collection": "Fall", "tags": ["North"],
        })
        with self.assertRaisesRegex(ValueError, "Supported files"):
            self.publish(b"unknown type", "broken.unsupported")
        two = self.publish(b"id,qty\n0008,9\n", "next.csv")
        self.assertEqual([one["status"], two["status"]], ["imported", "imported"])
        with contextlib.closing(store.connect(self.path)) as db:
            sources = store.sources(db, self.owner)
            self.assertEqual([s["name"] for s in sources], ["sample.csv", "next.csv"])
            self.assertEqual(sources[0]["catalog"]["collection"], "Fall")
            self.assertEqual(sources[0]["config"]["role"], "reference")
            row = db.execute("SELECT original FROM revisions WHERE source=?", (one["source_id"],)).fetchone()
            self.assertEqual(row["original"], raw)

    def test_duplicate_or_collision_does_not_change_the_source(self):
        raw = b"id,qty\n0007,2\n"
        first = self.publish(raw)
        replay = self.publish(raw, parser=lambda *_: self.fail("Identical bytes were parsed again"))
        self.assertEqual(replay, {**first, "status": "unchanged"})
        with self.assertRaisesRegex(ValueError, "Rename"):
            self.publish(raw.replace(b"2", b"3"), parser=lambda *_: self.fail("Filename collision was parsed"))
        with contextlib.closing(store.connect(self.path)) as db:
            self.assertEqual(store.head(db, self.owner, "sample.csv")["head"], first["version"])
            self.assertEqual(db.execute("SELECT count(*) FROM revisions").fetchone()[0], 1)

    def test_normal_route_parses_before_the_write_transaction(self):
        raw = b"sku,qty\n001,2\n"
        with contextlib.closing(store.connect(self.path)) as db, db:
            def parser(name, data):
                self.assertFalse(db.in_transaction)
                return extract(name, data)

            result = batch_import.publish_one(
                db, self.owner, {"name": "normal.csv", "data": base64.b64encode(raw).decode()},
                parse_file=parser, default_config=app.defaults, normalize_name=app.safe_name,
            )
            self.assertTrue(db.in_transaction)
            self.assertEqual(result["status"], "imported")

    def test_first_visible_nonempty_section(self):
        def visible_after_skips(name, data):
            tables = extract(name, data)
            return [
                {**tables[0], "name": "Hidden", "hidden": True},
                {**tables[0], "name": "Empty", "rows": []},
                {**tables[0], "name": "Chosen"},
                {**tables[0], "name": "Later"},
            ]
        item = self.publish(b"id,qty\n0007,2\n", parser=visible_after_skips)
        self.assertEqual(item["table"], "Chosen")
        with contextlib.closing(store.connect(self.path)) as db:
            self.assertEqual(len(store.sources(db, self.owner)[0]["tables"]), 4)

    def test_rejects_invalid_base64_and_body_without_writing(self):
        with contextlib.closing(store.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for body in (
                {"name": "bad.csv", "data": "%%"},
                {"name": "../bad.csv", "data": "YQ=="},
                {"name": "bad.csv", "data": 5},
                {"name": "bad.csv", "data": "YQ==", "role": "orders"},
            ):
                with self.subTest(body=body), self.assertRaises(ValueError):
                    batch_import.publish_one(
                        db, self.owner, body, parse_file=extract,
                        default_config=app.defaults, normalize_name=app.safe_name,
                    )
            self.assertEqual(store.sources(db, self.owner), [])

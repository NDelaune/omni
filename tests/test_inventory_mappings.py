import tempfile
from pathlib import Path
import unittest

import inventory
import store
import inventory_mappings as mappings


class InventoryMappings(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "omni.sqlite"
        store.initialize(path)
        db = store.connect(path)
        self.addCleanup(db.close)
        mappings.initialize(db)
        self.db = db
        self.owner = ("acme", "owner")
        self.reader = ("acme", "reader")
        self.other = ("elsewhere", "owner")
        self.store = inventory.create_store(db, self.owner, "Downtown")["id"]
        self.headers = ["Item code", "On hand", "Product", "Min units"]
        self.columns = {"sku": 0, "quantity": 1, "name": 2, "reorder_at": 3}

    def test_remaps_reordered_and_case_normalized_columns(self):
        self.assertIsNone(mappings.suggest(self.db, self.owner, self.store, self.headers))
        mappings.save(self.db, self.owner, self.store, self.headers, self.columns)
        migrated = ["min units", "  ITEM   CODE  ", "Import note", "product", "ON HAND"]
        self.assertEqual(
            mappings.suggest(self.db, self.owner, self.store, migrated),
            {"sku": 1, "quantity": 4, "name": 3, "reorder_at": 0},
        )

    def test_missing_duplicate_or_changed_heading_never_silently_applies(self):
        mappings.save(self.db, self.owner, self.store, self.headers, self.columns)
        for headers in (
            ["Item code", "On hand", "Product"],
            ["Item code", "On hand", "Product", "Min units", "ON HAND"],
            ["Item-code", "On hand", "Product", "Min units"],
        ):
            with self.subTest(headers=headers):
                self.assertIsNone(mappings.suggest(self.db, self.owner, self.store, headers))

    def test_rejects_ambiguous_and_invalid_selection(self):
        for headers, cols in (
            (["Item code", "On hand", "Product", "Min units", "item CODE"], self.columns),
            (["", *self.headers[1:]], self.columns),
            (self.headers, {**self.columns, "sku": True}),
            (self.headers, {**self.columns, "quantity": None}),
            (self.headers, {**self.columns, "name": 0}),
        ):
            with self.subTest(headers=headers, cols=cols), self.assertRaises(ValueError):
                mappings.save(self.db, self.owner, self.store, headers, cols)

    def test_templates_are_per_caller_store_and_tenant(self):
        minimal = {**self.columns, "name": None, "reorder_at": None}
        mappings.save(self.db, self.owner, self.store, self.headers, minimal)
        another = inventory.create_store(self.db, self.owner, "Uptown")["id"]
        self.assertIsNone(mappings.suggest(self.db, self.owner, another, self.headers))
        self.assertIsNone(mappings.suggest(self.db, self.reader, self.store, self.headers))
        with self.assertRaises(PermissionError):
            mappings.suggest(self.db, self.other, self.store, self.headers)
        self.assertEqual(
            mappings.suggest(self.db, self.owner, self.store, ["On hand", "Item code"]),
            {"sku": 1, "quantity": 0, "name": None, "reorder_at": None},
        )
        mappings.save(self.db, self.owner, self.store, self.headers, self.columns)
        self.assertEqual(
            mappings.suggest(self.db, self.owner, self.store, self.headers),
            self.columns,
        )
        self.db.execute("DELETE FROM inventory_stores WHERE id=?", (self.store,))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM inventory_mappings").fetchone()[0], 0)

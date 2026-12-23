"""Synthetic shared-mode application acceptance; no Docker or external deployment."""

import base64
import io
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

import app
import store
from scripts.workspace_backup import copy_workspace


ORIGIN = "https://omni-staging.example.invalid"


class SharedStagingAcceptance(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="omni-synthetic-staging-")
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.path = self.directory / "staging.sqlite3"
        self.server = app.Application(self.path, ORIGIN, shared=True)
        with closing(store.connect(self.path)) as db, db:
            self.owner = store.issue(db, "Fictional North", "owner", ttl_days=30)
            self.reader = store.issue(db, "Fictional North", "reviewer", ttl_days=30)
            self.outsider = store.issue(db, "Fictional South", "reviewer", ttl_days=30)
        # Exercise the real file parser with only bundled fiction. This is not
        # evidence that the Docker runtime or its isolation was exercised.
        parse = app.parse

        def parse_fixture(name, data, isolated):
            self.assertTrue(isolated)
            return parse(name, data, isolated=False)

        parser = patch.object(app, "parse", side_effect=parse_fixture)
        parser.start()
        self.addCleanup(parser.stop)

    def call(self, route, token, body=None, acceptable=(200,)):
        data = b"" if body is None else json.dumps(body).encode()
        environ = {
            "HTTP_HOST": "omni-staging.example.invalid",
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_AUTHORIZATION": "Bearer " + token,
            "PATH_INFO": "/api/" + route,
            "REQUEST_METHOD": "GET" if body is None else "POST",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(data)),
            "wsgi.input": io.BytesIO(data),
        }
        response = []
        content = b"".join(
            self.server(environ, lambda status, headers: response.append((status, dict(headers))))
        )
        status, headers = response[0]
        code = int(status.split()[0])
        self.assertIn(code, acceptable, content[:300])
        self.assertEqual(headers["Cache-Control"], "no-store")
        if headers["Content-Type"] == "application/json":
            content = json.loads(content)
        return code, content

    def get(self, route, token, body=None, code=200):
        return self.call(route, token, body, (code,))[1]

    def test_shared_close_through_grant_withdraw_restore_and_source_deletion(self):
        self.get("sample", self.owner, {})
        self.get("sample", self.outsider, {})
        self.assertTrue(self.get("workspace", self.owner)["shared"])
        visible = self.get("workspace", self.owner)["sources"]
        orders = next(s for s in visible if s["config"]["role"] == "orders")
        sid = orders["id"]
        original = f"source/{sid}/original/{orders['version']}"
        pivot = {"id": sid, "group": 0, "column": None, "measure": None}
        search = {"query": "PO-1048"}
        southern_ids = {s["id"] for s in self.get("export", self.outsider)["sources"]}
        self.assertTrue(southern_ids)
        self.assertTrue(southern_ids.isdisjoint({s["id"] for s in visible}))
        self.get(original, self.outsider, code=403)
        self.assertFalse(self.get("workspace", self.outsider)["invitations"])

        for source in visible:
            self.get("grant", self.owner, {"id": source["id"], "user": "reviewer"})
        self.assertEqual(
            {s["id"] for s in self.get("workspace", self.reader)["invitations"]},
            {s["id"] for s in visible},
        )
        self.get(original, self.reader, code=403)
        self.get(f"source/{sid}", self.reader, code=403)
        self.assertFalse(self.get("search", self.reader, search)["hits"])
        for source in visible:
            self.get("accept", self.reader, {"id": source["id"]})

        self.assertEqual(self.get(original, self.reader), (app.ROOT / "examples" / orders["name"]).read_bytes())
        self.assertTrue(self.get(f"source/{sid}", self.reader)["tables"])
        self.assertTrue(self.get("search", self.reader, search)["hits"])
        self.assertTrue(self.get("pivot", self.reader, pivot))
        unconfirmed = self.get("export", self.reader)
        alias = next(i for i in unconfirmed["issues"] if i.get("alias"))
        self.get("alias-confirm", self.reader, alias)
        self.assertEqual(self.get("export", self.reader)["lines"][0]["outstanding"], "24")
        with closing(load_workbook(io.BytesIO(self.get("workbook", self.reader)), read_only=True)) as workbook:
            self.assertEqual(workbook["Purchase orders"]["G2"].value, 24)
        self.get("snapshot", self.reader, {})
        self.get("snapshot", self.owner, {})
        self.assertEqual(self.get("history", self.reader)[0]["lines"][0]["outstanding"], "24")

        self.get("revoke", self.owner, {"id": sid, "user": "reviewer"})
        self.assert_withdrawn(sid, original, pivot)
        self.assertEqual({s["id"] for s in self.get("export", self.outsider)["sources"]}, southern_ids)

        backup = self.directory / "backup.sqlite3"
        restore = self.directory / "restored.sqlite3"
        copy_workspace(self.path, backup)
        copy_workspace(backup, restore)
        self.server = app.Application(restore, ORIGIN, shared=True)
        self.assert_withdrawn(sid, original, pivot)
        self.assertEqual(self.get(original, self.owner), (app.ROOT / "examples" / orders["name"]).read_bytes())
        self.assertTrue(self.get("history", self.owner))
        self.assertEqual({s["id"] for s in self.get("export", self.outsider)["sources"]}, southern_ids)
        with closing(store.connect(restore)) as db:
            actions = {row[0] for row in db.execute(
                "SELECT action FROM audit WHERE tenant=? AND source=?", ("Fictional North", sid)
            )}
            self.assertTrue({"grant", "accept-source", "revoke", "download-original"} <= actions)

        self.get("delete", self.owner, {"id": sid})
        self.assertFalse(self.get("history", self.owner))
        self.get(original, self.owner, code=403)
        self.assert_withdrawn(sid, original, pivot)
        self.assertEqual({s["id"] for s in self.get("export", self.outsider)["sources"]}, southern_ids)

    def assert_withdrawn(self, sid, original, pivot):
        self.get(original, self.reader, code=403)
        self.get(f"source/{sid}", self.reader, code=403)
        self.get("pivot", self.reader, pivot, code=403)
        self.assertFalse(any(h["id"] == sid for h in self.get("search", self.reader, {"query": "PO-1048"})["hits"]))
        report = self.get("export", self.reader)
        self.assertNotIn(sid, {s["id"] for s in report["sources"]})
        # Receipts the reviewer is still allowed to see may yield receipt-only
        # rows, but the withdrawn order's quantities/evidence must be absent.
        for line in report["lines"]:
            self.assertIsNone(line["ordered"])
            self.assertNotIn(sid, {e["source_id"] for e in line["evidence"]})
        self.assertFalse(self.get("history", self.reader))
        with closing(load_workbook(io.BytesIO(self.get("workbook", self.reader)), read_only=True)) as workbook:
            self.assertNotIn(sid, {r[0] for r in workbook["Evidence"].values})

    def test_concurrent_refreshes_keep_only_the_winning_revision_active(self):
        self.get("sample", self.owner, {})
        original = next(s for s in self.get("workspace", self.owner)["sources"] if s["config"]["role"] == "orders")
        data = base64.b64encode((app.ROOT / "examples" / original["name"]).read_bytes()).decode()
        payload = {"name": original["name"], "data": data}
        previews = [self.get("preview", self.owner, payload) for _ in range(2)]
        self.assertEqual([p["base"] for p in previews], [original["version"]] * 2)

        def publish(number):
            return self.call("import", self.owner, {
                **payload,
                "base": previews[number]["base"],
                "config": {**original["config"], "coverage": f"Synthetic refresh {number}"},
            }, (200, 400))

        with ThreadPoolExecutor(max_workers=2) as threads:
            results = list(threads.map(publish, range(2)))
        self.assertCountEqual([code for code, _ in results], [200, 400])
        active = next(s for s in self.get("workspace", self.owner)["sources"] if s["id"] == original["id"])
        self.assertEqual(active["version"], next(r["version"] for c, r in results if c == 200))
        self.assertIn("Source changed during preview", next(r["error"] for c, r in results if c == 400))
        self.assertEqual(
            self.get(f"source/{original['id']}/original/{original['version']}", self.owner),
            base64.b64decode(data),
        )

import contextlib
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import unittest
from unittest.mock import patch
import inventory
import store
from scripts import approved_feed_runner as runner
import test_workspace

ROOT = Path(__file__).resolve().parents[1]


class ApprovedFeeds(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.db.parent
        self.source = self.root / "export.csv"
        self.manifest = self.root / "approved.json"
        self.state = self.root / "state.sqlite3"
        self.who = ("acme", "owner")
        self.site = self.fx.call("inventory-store", {"name": "Practice north"})["id"]
        self.other = self.fx.call("inventory-store", {"name": "Practice south"})["id"]
        self.now = int(time.time())
        self.m = dict(kind="aws-quick-csv", source=self.source.name, company=self.who[0],
                      owner=self.who[1], store_id=self.site, store_code="N01",
                      snapshot="north-feed.csv", columns=["sku", "quantity", "as_of", "store_code"],
                      max_age_minutes=30)
        self.profile()
        self.csv()

    def profile(self):
        self.manifest.write_text(json.dumps(self.m), encoding="utf-8")

    def iso(self, t):
        return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def csv(self, rows=(("00037", 8), ("00042", 3)), at=None, code="N01"):
        stamp = self.iso(self.now-10 if at is None else at)
        self.source.write_text("sku,quantity,as_of,store_code\n" + "".join(
            f"{sku},{n},{stamp},{code}\n" for sku,n in rows), encoding="utf-8")

    def tick(self, offset=0):
        return runner.run_due(self.manifest, self.fx.db, self.state, 5, lambda: self.now + offset)

    def current(self):
        with contextlib.closing(store.connect(self.fx.db)) as db:
            return next(s for s in store.sources(db,self.who) if s["name"] == self.m["snapshot"])

    def body(self, src=None):
        s=src or self.current()
        return {"store": self.site, "source":s["id"], "version":s["version"],
                "counted_on":s["config"]["approved_feed"]["as_of"][:10],
                "columns":{"sku":0,"quantity":1,"name":None,"reorder_at":None}}

    def count(self, body):
        pending=self.fx.call("inventory-preview", body)
        return self.fx.call("inventory-save", {**body,"previous":pending["previous"],
                    "identity_receipt":pending["identity_receipt"],
                    "correction_revision":pending["correction_revision"]})

    def test_cli_read_only_catalog_and_operator_confirmed_counts(self):
        original=self.source.read_bytes()
        res=subprocess.run([sys.executable,str(ROOT/"scripts/approved_feed_runner.py"),
            "--manifest",str(self.manifest),"--db",str(self.fx.db),"--state",str(self.state)],
            capture_output=True,text=True,timeout=30,check=True)
        self.assertEqual(json.loads(res.stdout)["status"],"refreshed")
        self.assertNotIn("00037",res.stdout)
        self.assertNotIn(str(self.source),res.stdout)
        self.assertEqual(original,self.source.read_bytes())
        first=self.current()
        self.assertEqual(first["tables"][0]["rows"][1]["values"][:2],["00037","8"])
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(store.catalog_entries(db,self.who)[first["id"]]["origin"],"aws-quick")
        self.assertEqual(self.fx.call("inventory-list",{"store":self.site})["rows"],[])
        self.fx.call("inventory-preview",{**self.body(),"store":self.other},status=400)
        self.fx.call("inventory-preview",{**self.body(),"counted_on":"2020-01-01"},status=400)
        self.fx.call("inventory-preview",{**self.body(),"columns":{"sku":1,"quantity":0,"name":None,"reorder_at":None}},status=400)
        self.count(self.body())
        self.csv(rows=(("00037",4),),at=self.now-5)
        self.assertEqual(self.tick(60)["status"],"not_due")
        self.assertEqual(self.tick(301)["status"],"refreshed")
        self.assertNotEqual(self.current()["version"],first["version"])
        self.fx.call("inventory-preview",self.body(first),status=400)
        self.assertEqual({r["sku"]:r["on_hand"] for r in self.fx.call("inventory-list",{"store":self.site})["rows"]},{"00037":8,"00042":3})
        self.count(self.body())
        self.assertEqual({r["sku"]:r["on_hand"] for r in self.fx.call("inventory-list",{"store":self.site})["rows"]},{"00037":4,"00042":3})
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM revisions WHERE source=?",(first["id"],)).fetchone()[0],2)

    def test_manual_import_cannot_strip_feed_binding(self):
        import base64
        import app
        self.assertEqual(self.tick()["status"],"refreshed")
        original=self.current()
        raw=b"sku,quantity\\n00037,123\\n".replace(b"\\n",b"\n")
        config=app.defaults(app.parse("manual.csv",raw)[0],"reference")
        self.fx.call("import", {"name":self.m["snapshot"],
             "data":base64.b64encode(raw).decode(),"base":original["version"],"config":config},status=400)
        current=self.current()
        self.assertEqual(current["version"],original["version"])
        self.assertIn("approved_feed",current["config"])

    def test_duplicate_wrong_store_missing_stale_and_conflict_preserve_snapshot(self):
        self.assertEqual(self.tick()["status"],"refreshed")
        first=self.current()["version"]
        self.assertEqual(self.tick(300)["status"],"unchanged")
        self.csv(rows=(("00037",6),),at=self.now-10)
        self.assertEqual(self.tick(600)["status"],"failed") # same timestamp but conflicting bytes
        self.assertEqual(self.current()["version"],first)
        self.assertIn("failed",self.current()["warning"])
        self.fx.call("inventory-preview",self.body(),status=400)
        self.csv(rows=(("00037",6),("00037",7)),at=self.now-5)
        self.assertEqual(self.tick(900)["status"],"failed")
        self.csv(rows=(("00037",6),),at=self.now-5,code="N02")
        self.assertEqual(self.tick(1200)["status"],"failed")
        self.source.unlink()
        failed=self.tick(1500)
        self.assertEqual((failed["status"],failed["last_success"]),("failed",self.now+300))
        self.csv(at=self.now-3600)
        self.assertEqual(self.tick(1800)["status"],"failed")
        self.assertEqual(self.current()["version"],first)
        self.csv(at=self.now+1799)
        self.assertEqual(self.tick(2100)["status"],"refreshed")
        self.assertEqual(self.current()["warning"],"")

    def test_sqlite_view_and_pos_connector_distinct(self):
        self.m.update(kind="pos-csv",snapshot="pos.csv")
        self.profile()
        self.assertEqual(self.tick()["status"],"refreshed")
        pos=self.current()
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertIn("pos-csv",store.catalog_entries(db,self.who)[pos["id"]]["tags"])
        self.source=self.root/"source.sqlite3"
        with contextlib.closing(sqlite3.connect(self.source)) as db,db:
            db.execute("CREATE TABLE items(sku TEXT, quantity INTEGER, as_of TEXT, store_code TEXT)")
            db.execute("INSERT INTO items VALUES(?,?,?,?)",("00037",15,self.iso(self.now-5),"N01"))
            db.execute("CREATE VIEW approved AS SELECT * FROM items")
        self.m.update(kind="sqlite-view",snapshot="sqlite.csv",source=self.source.name,view="approved")
        self.profile()
        original=self.source.read_bytes()
        self.assertEqual(self.tick()["status"],"refreshed")
        self.assertEqual(original,self.source.read_bytes())
        self.assertEqual(self.current()["tables"][0]["rows"][1]["values"][:2],["00037","15"])
        self.m.update(view="items",snapshot="bad-view.csv")
        self.profile()
        self.assertEqual(self.tick()["status"],"failed")
        self.assertEqual(original,self.source.read_bytes())

    def test_stopped_scheduler_stale_ui_and_revoked_owner(self):
        self.m["max_age_minutes"]=5
        self.profile()
        self.csv(at=self.now-301)
        self.assertEqual(self.tick()["status"],"failed")
        self.csv(at=self.now)
        self.assertEqual(self.tick(300)["status"],"refreshed")
        # A frozen API clock ensures we test expiry without waiting.
        class Later(datetime):
            @classmethod
            def now(cls,tz=None):
                return datetime.fromtimestamp(self.now+301,tz)
        with patch("inventory.datetime",Later):
            self.fx.call("inventory-preview",self.body(),status=400)
        with contextlib.closing(store.connect(self.fx.db)) as db,db:
            store.revoke_key(db,*self.who)
        self.csv(at=self.now+599)
        self.assertEqual(self.tick(600)["status"],"failed")

    def test_protected_paths_busy_and_profile_change(self):
        with self.assertRaises(ValueError):
            runner.run_due(self.manifest,self.fx.db,self.source,5,lambda:self.now)
        with contextlib.closing(sqlite3.connect(self.state)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.tick(),{"status":"busy"})
        self.assertEqual(self.tick()["status"],"refreshed")
        old=self.current()
        self.m["max_age_minutes"]=45
        self.profile()
        self.assertEqual(self.tick(300)["status"],"failed")
        self.assertEqual(self.current()["version"],old["version"])
        self.assertEqual(self.current()["warning"],"")

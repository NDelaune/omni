"""Movement ledger exercises through the real WSGI request entry point."""
import base64
import contextlib
import unittest

import app
import inventory
import store
from extract import extract
import test_workspace

HEADER = "store_id,sku,movement_date,movement_id,kind,quantity\n"
COLUMNS = {"sku":0,"quantity":1,"name":None,"reorder_at":None}


class MovementLedger(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.site = self.fx.call("inventory-store",{"name":"Practice"})["id"]
        self.other = self.fx.call("inventory-store",{"name":"Other"})["id"]
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            self.manager = store.issue(db,"acme","manager")
            inventory.set_store_access(db,("acme","owner"),self.site,"reader","staff")
            inventory.set_store_access(db,("acme","owner"),self.site,"manager","manager")

    def source(self,name,raw,key=None,base=None):
        data=raw.encode()
        cfg=app.defaults(extract(name,data)[0],"reference")
        version=self.fx.call("import",{"name":name,"data":base64.b64encode(data).decode(),
                                     "base":base,"config":cfg},key=key)["version"]
        sid=next(s["id"] for s in self.fx.call("workspace", key=key)["sources"] if s["name"]==name)
        return {"source":sid,"version":version}

    def movements(self,name,lines,*,site=None,key=None,base=None):
        site=self.site if site is None else site
        return self.source(name,HEADER+"".join(f"{site},0007,{line}\n" for line in lines),
                           key=key,base=base)

    def preview(self,ref,*,site=None,key=None,status=200):
        return self.fx.call("inventory-movement-preview",
                           {"store":self.site if site is None else site,**ref},key=key,status=status)

    def save(self,ref,review,*,site=None,key=None,status=200,**changes):
        return self.fx.call("inventory-movement-save",{
            "store":self.site if site is None else site,**ref,
            "receipt":review.get("receipt"),"confirm":True,**changes},key=key,status=status)

    def approve(self,ref,**kwargs):
        return self.save(ref,self.preview(ref,**kwargs),**kwargs)

    def listing(self,*,key=None,status=200,**filters):
        return self.fx.call("inventory-movement-list",{"store":self.site,**filters},key=key,status=status)

    def count(self,name,day,on_hand):
        ref=self.source(name,f"sku,quantity\n0007,{on_hand}\n")
        body={**ref,"store":self.site,"counted_on":day,"columns":COLUMNS}
        prior=self.fx.call("inventory-preview",body)["previous"]
        self.fx.call("inventory-save",{**body,"previous":prior})

    def reconcile(self,**changes):
        return self.fx.call("inventory-movement-reconcile",{
            "store":self.site,"sku":"0007","opening_date":"2026-10-01",
            "closing_date":"2026-10-04","complete":True,"boundaries_clear":True,**changes})

    def test_approval_search_and_all_movement_kinds(self):
        a=self.movements("delivery.csv",["2026-10-02,r1,receipt,10","2026-10-02,r2,return_in,1"])
        b=self.movements("sales.csv",["2026-10-03,s1,sale,3","2026-10-03,s2,return_out,1"])
        c=self.movements("transfer.csv",["2026-10-03,t1,transfer_in,2","2026-10-03,t2,transfer_out,2"])
        review=self.preview(a)
        self.assertEqual(review["rows"][0]["sku"],"0007")
        self.assertEqual(self.listing()["rows"],[])
        self.save(a,review,confirm=False,status=400)
        self.assertEqual(self.save(a,review)["saved"],2)
        self.assertEqual(self.save(a,review)["saved"],0)
        self.assertTrue(self.preview(a)["already_approved"])
        self.assertEqual(self.approve(b)["saved"],2)
        self.approve(c)
        self.assertEqual(len(self.listing()["rows"]),6)
        sale=self.listing(query="0007",kind="sale",start="2026-10-03",end="2026-10-03")["rows"]
        self.assertEqual([(r["movement_id"],r["signed"]) for r in sale],[("s1",-3)])
        self.assertEqual(self.listing(query="0008")["rows"],[])
        self.fx.api=app.Application(self.fx.db,"http://localhost")
        self.assertEqual(len(self.listing()["rows"]),6)
        with contextlib.closing(store.connect(self.fx.db)) as db:
            self.assertEqual(db.execute(
                "SELECT count(*) FROM audit WHERE action='approve-inventory-movements'").fetchone()[0],3)

    def test_overlapping_ids_and_stale_preview_fail_atomically(self):
        a=self.movements("a.csv",["2026-10-02,r1,receipt,10"])
        b=self.movements("b.csv",["2026-10-03,s1,sale,3","2026-10-02,r1,receipt,11"])
        p=self.preview(b)
        self.approve(a)
        self.save(b,p,status=400)
        self.preview(b,status=400)
        self.assertEqual([r["movement_id"] for r in self.listing()["rows"]],["r1"])
        c=self.movements("c.csv",["2026-10-02,r2,receipt,8"])
        p=self.preview(c)
        newer=self.movements("c.csv",["2026-10-02,r2,receipt,9"],base=c["version"])
        self.save(c,p,status=400)
        self.save(newer,p,status=400)
        self.assertEqual(self.approve(newer)["saved"],1)

    def test_malformed_mixed_store_and_missing_confirmation(self):
        for i,lines in enumerate([
            ["2026-10-02,dup,receipt,10","2026-10-03,dup,sale,3"],
            ["2026-10-02,r1,receipt,-1"],
            ["2026-10-02,r2,receipt,1.5"],
            ["2026-10-02,r3,unknown,10"],
            ["2026-02-30,r4,receipt,10"],
        ]):
            self.preview(self.movements(f"bad-{i}.csv",lines),status=400)
        mixed=self.source("mixed.csv",HEADER+f"{self.site},0007,2026-10-02,a,sale,1\n"
                          f"{self.other},001,2026-10-02,b,sale,1\n")
        self.preview(mixed,status=400)
        other=self.movements("other.csv",["2026-10-02,x,sale,1"],site=self.other)
        self.preview(other,status=400)
        self.assertEqual(self.listing()["rows"],[])

    def test_roles_source_ownership_restriction_and_deleted_evidence(self):
        staffref=self.movements("staff.csv",["2026-10-02,r1,receipt,10"],key=self.fx.reader)
        self.preview(staffref,key=self.fx.reader,status=403)
        self.fx.call("grant",{"id":staffref["source"],"user":"manager"},key=self.fx.reader)
        self.fx.call("accept",{"id":staffref["source"]},key=self.manager)
        self.preview(staffref,key=self.manager,status=403)
        ref=self.movements("manager.csv",["2026-10-02,r2,receipt,10"],key=self.manager)
        review=self.preview(ref,key=self.manager)
        self.save(ref,review,key=self.fx.reader,status=403)
        self.save(ref,review,key=self.manager)
        self.listing(key=self.fx.outsider,status=403)
        self.assertEqual(self.listing(key=self.manager)["rows"][0]["source_id"],ref["source"])
        restricted=self.listing(key=self.fx.reader)["rows"][0]
        self.assertIsNone(restricted["source_id"])
        self.assertIsNone(restricted["source_version"])
        self.assertEqual(restricted["location"],"Restricted or removed source")
        self.fx.call("delete",{"id":ref["source"]},key=self.manager)
        self.assertIsNone(self.listing(key=self.manager)["rows"][0]["source_id"])
        self.assertEqual(self.listing()["rows"][0]["movement_id"],"r2")
        ref2=self.movements("manager-2.csv",["2026-10-02,r3,receipt,1"],key=self.manager)
        p=self.preview(ref2,key=self.manager)
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            inventory.set_store_access(db,("acme","owner"),self.site,"manager",None)
        self.save(ref2,p,key=self.manager,status=403)
        self.listing(key=self.manager,status=403)

    def test_compare_expected_actual_and_unknown(self):
        self.count("open.csv","2026-10-01",4)
        self.count("close.csv","2026-10-04",12)
        self.approve(self.movements("rec.csv",["2026-10-02,r1,receipt,10"]))
        self.approve(self.movements("sale.csv",["2026-10-03,s1,sale,3"]))
        r=self.reconcile()
        self.assertEqual((r["opening"],r["net_movement"],r["expected"],r["actual"],r["variance"]),
                         (4,7,11,12,1))
        self.assertEqual([(x["movement_id"],x["signed"]) for x in r["trace"]],[("r1",10),("s1",-3)])
        self.assertEqual(self.fx.call("inventory-list",{"store":self.site})["rows"][0]["on_hand"],12)
        for changes in [{"complete":False},{"boundaries_clear":False},{"sku":"7"},
                        {"closing_date":"2026-10-05"},{"opening_date":"2026-10-04"}]:
            z=self.reconcile(**changes)
            self.assertIsNone(z["expected"])
            self.assertTrue(z["reasons"])
        self.approve(self.movements("boundary.csv",["2026-10-04,b1,sale,1"]))
        self.assertIsNone(self.reconcile()["expected"])

    def test_no_invented_balance_for_ambiguous_or_voided_count(self):
        self.count("open.csv","2026-10-01",4)
        self.count("close.csv","2026-10-04",12)
        self.count("another.csv","2026-10-04",11)
        self.assertIsNone(self.reconcile()["expected"])
        # Integration contract: correction module creates the table. Simulate an
        # approved void record in the standalone ledger checkout if absent.
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='inventory_voids'").fetchone():
                db.execute("""CREATE TABLE inventory_voids(batch_id INTEGER PRIMARY KEY
                           REFERENCES inventory_batches(id) ON DELETE RESTRICT,
                           store_id INTEGER,actor TEXT,reason TEXT,voided_at TEXT)""")
            ids=db.execute("SELECT id FROM inventory_batches WHERE store_id=? AND counted_on=? ORDER BY id",
                           (self.site,"2026-10-04")).fetchall()
            db.execute("INSERT INTO inventory_voids(batch_id,store_id,actor,reason,voided_at) VALUES(?,?,?,?,?)",
                       (ids[-1][0],self.site,"owner","Wrong file",store.now()))
        self.assertEqual(self.reconcile()["actual"],12)
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            db.execute("INSERT INTO inventory_voids(batch_id,store_id,actor,reason,voided_at) VALUES(?,?,?,?,?)",
                       (ids[0][0],self.site,"owner","Wrong file",store.now()))
        self.assertIsNone(self.reconcile()["expected"])

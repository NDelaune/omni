import base64
from datetime import date, timedelta
import importlib
import unittest

workspace = importlib.import_module("test_workspace")


class StockBalance(unittest.TestCase):
    def setUp(self):
        self.fx = workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.seq = 0

    def store(self, name, key=None):
        return self.fx.call("inventory-store", {"name": name}, key=key)["id"]

    def count(self, site, rows, age=0, key=None):
        self.seq += 1
        raw = "SKU,Item name,Quantity,Reorder at\n" + "\n".join(rows) + "\n"
        src = self.fx.call("batch-import", {"name": f"counts-{self.seq}.csv",
                           "data":base64.b64encode(raw.encode()).decode()}, key=key)
        payload = {"store":site,"source":src["source_id"],"version":src["version"],
                   "columns":{"sku":0,"name":1,"quantity":2,"reorder_at":3},
                   "counted_on":(date.today()-timedelta(days=age)).isoformat()}
        preview = self.fx.call("inventory-preview",payload,key=key)
        self.fx.call("inventory-save",{**payload,"previous":preview["previous"]},key=key)

    def test_deterministic_allocation_and_read_only(self):
        donor, east, west = [self.store(x) for x in ["Donor", "East", "West"]]
        self.count(donor, ["0007,Pen,12,5"])
        self.count(east, ["0007,Pen,0,3"])
        self.count(west, ["0007,Pen,1,5"])
        before = self.fx.call("inventory-list", {"store":donor})
        plan = self.fx.call("stock-balance", {})
        rows = plan["rows"]
        self.assertEqual([r["units"] for r in rows],[4,2])
        self.assertEqual([r["donor_after"] for r in rows],[8,6])
        self.assertEqual([r["donor_before"] for r in rows],[12,8])
        self.assertEqual([r["recipient_after"] for r in rows],[4,3])
        self.assertTrue(all(r["sku"]=="0007" for r in rows))
        self.assertEqual(self.fx.call("stock-balance", {}),plan)
        self.assertEqual(before,self.fx.call("inventory-list", {"store":donor}))

    def test_exclude_mismatched_names_unknown_threshold_stale_counts_and_sku(self):
        a,b=[self.store(x) for x in ["A","B"]]
        self.count(a, ["A,Pen,12,3","B,Pencil,12,","C,Ruler,12,3","001,Clip,12,3","D,,12,3","E,Ink,12,3","F,Tape,12,3"])
        self.count(b, ["A,Other Pen,0,2","B,Pencil,0,2","C,Ruler,0,2","1,Clip,0,2","D,,0,2","E,Ink,0,","F,Tape,0,3"],age=7)
        # Make newer eligible counts for every exclusion except stale C; newest unknown F cannot fall back.
        self.count(b, ["A,Other Pen,0,2","B,Pencil,0,2","1,Clip,0,2","D,,0,2","E,Ink,0,","F,Tape,0,"])
        self.assertEqual(self.fx.call("stock-balance", {})["rows"],[])
        self.assertEqual([r["sku"] for r in self.fx.call("stock-balance", {"days":8})["rows"]],["C"])

    def test_store_scope_and_tenant_isolation(self):
        a,b=[self.store(x) for x in ["A","B"]]
        other=self.store("Other tenant",self.fx.outsider)
        self.count(a,["X,Pen,10,3"])
        self.count(b,["X,Pen,0,3"])
        self.count(other,["X,Pen,50,3"],key=self.fx.outsider)
        self.assertEqual(self.fx.call("stock-balance",{})["rows"][0]["donor"],"A")
        self.assertEqual(self.fx.call("stock-balance",{},key=self.fx.outsider)["rows"],[])
        self.fx.call("inventory-access",{"store":a,"user":"reader","role":"manager"})
        self.assertEqual(self.fx.call("stock-balance",{},key=self.fx.reader)["stores"],1)
        self.fx.call("inventory-access",{"store":b,"user":"reader","role":"manager"})
        self.assertEqual(self.fx.call("stock-balance",{},key=self.fx.reader)["rows"][0]["recipient"],"B")
        self.fx.call("inventory-access",{"store":b,"user":"reader","role":None})
        self.assertEqual(self.fx.call("stock-balance",{},key=self.fx.reader)["rows"],[])
        self.fx.call("stock-balance",{"days":0},status=400)

    def test_limited_output(self):
        a,b=[self.store(x) for x in ["A","B"]]
        self.count(a,[f"S{i:03},Pen,8,2" for i in range(101)])
        self.count(b,[f"S{i:03},Pen,0,1" for i in range(101)])
        result=self.fx.call("stock-balance",{})
        self.assertEqual(len(result["rows"]),100)
        self.assertTrue(result["truncated"])

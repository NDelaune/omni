import base64
import contextlib
import unittest
import app
import inventory
import store
from extract import extract
import test_workspace

COLS = {"sku": 0, "quantity": 1, "name": None, "reorder_at": None}
HEADER = "store_id,sku,movement_date,movement_id,kind,quantity\n"

class Discrepancy(unittest.TestCase):
    def setUp(self):
        self.fx = test_workspace.Workspace()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.site = self.fx.call("inventory-store", {"name":"Practice"})["id"]
        self.other = self.fx.call("inventory-store", {"name":"Other"})["id"]
        self.save("2026-10-01", 4, "opening")
        self.save("2026-10-04", 12, "closing")
        with contextlib.closing(store.connect(self.fx.db)) as db, db:
            self.manager = store.issue(db, "acme", "manager")
            inventory.set_store_access(db, ("acme", "owner"), self.site, "manager", "manager")
            inventory.set_store_access(db, ("acme", "owner"), self.site, "reader", "staff")

    def source(self, name, raw, key=None, base=None, header=0, end=None):
        raw = raw.encode()
        config = app.defaults(extract(name, raw)[0], "reference")
        config["header"] = header
        if end is not None:
            config["end"] = end
        version = self.fx.call("import", {"name": name, "data": base64.b64encode(raw).decode(),
             "base":base, "config":config}, key=key)["version"]
        sid = next(r["id"] for r in self.fx.call("workspace", key=key)["sources"] if r["name"] == name)
        return {"source":sid, "version":version}

    def save(self, day, count, name):
        source = self.source(name+".csv", f"sku,quantity\n0007,{count}\n")
        b = {**source, "store": self.site, "counted_on":day, "columns":COLS}
        self.fx.call("inventory-save", {**b, "previous": self.fx.call("inventory-preview", b)["previous"]})

    def movements(self, lines, name="movements.csv", key=None):
        return self.source(name, HEADER + "".join(f"{self.site},0007,{line}\n" for line in lines), key=key)

    def body(self, ref, **changes):
        return {"store":self.site, "sku":"0007", "opening_date":"2026-10-01", "closing_date":"2026-10-04",
                "complete":True, "boundaries_clear":True, **ref, **changes}

    def assert_unknown(self, ref, **changes):
        result = self.fx.call("inventory-discrepancy", self.body(ref, **changes))
        self.assertIsNone(result["variance"])
        self.assertIsNone(result["expected"])
        self.assertTrue(result["reasons"])
        self.assertEqual(result["trace"], [])

    def test_expected_variance_trace_and_read_only(self):
        ref = self.movements(["2026-10-02,r1,receipt,10", "2026-10-03,s1,sale,3"])
        result = self.fx.call("inventory-discrepancy", self.body(ref))
        self.assertEqual((result["opening"],result["net_movement"],result["expected"],result["actual"],result["variance"]), (4,7,11,12,1))
        self.assertEqual([(r["movement_id"],r["signed"]) for r in result["trace"]], [("r1",10),("s1",-3)])
        self.assertTrue(all(r["location"] for r in result["trace"]))
        self.assertEqual(self.fx.call("inventory-list", {"store":self.site})["rows"][0]["on_hand"],12)

    def test_missing_ambiguous_and_incomplete(self):
        ref = self.movements(["2026-10-02,r1,receipt,10"])
        self.assert_unknown(ref, complete=False)
        self.assert_unknown(ref, boundaries_clear=False)
        self.assert_unknown(ref, version="stale")
        self.assert_unknown(ref, sku="7")
        self.assert_unknown(ref, opening_date="2026-10-04")
        self.assert_unknown(ref, closing_date="2026-10-02")
        self.save("2026-10-04", 13, "second-closing")
        self.assert_unknown(ref)

    def test_invalid_overlapping_and_boundary_movements(self):
        for i, lines in enumerate([
            ["2026-10-02,r,receipt,10", "2026-10-03,r,sale,3"],
            ["2026-10-04,r,receipt,10"],
            ["2026-10-02,r,receipt,-10"],
            ["2026-10-02,r,unknown,10"],
            ["2026-10-02,r,sale,10"],
            ["2026-02-30,r,receipt,10"],
        ]):
            self.assert_unknown(self.movements(lines, name=f"invalid-{i}.csv"))

    def test_zero_and_absence_require_confirmation(self):
        ref = self.movements(["2026-10-02,r,receipt,0"])
        result = self.fx.call("inventory-discrepancy", self.body(ref))
        self.assertEqual((result["expected"],result["variance"]), (4,8))
        self.assertEqual(result["trace"][0]["quantity"],0)
        self.save("2026-10-05",0,"empty")
        ref = self.movements(["2026-10-03,r,sale,4"], name="zero.csv")
        result = self.fx.call("inventory-discrepancy", self.body(ref,closing_date="2026-10-05"))
        self.assertEqual((result["actual"],result["expected"],result["variance"]), (0,0,0))
        ref = self.movements(["2026-09-30,r,receipt,99"], name="outside.csv")
        result = self.fx.call("inventory-discrepancy", self.body(ref))
        self.assertEqual(result["net_movement"], 0)
        self.assert_unknown(ref, complete=False)

    def test_access_to_source_and_store_both_required(self):
        ref = self.movements(["2026-10-02,r,receipt,10"], key=self.fx.reader)
        self.fx.call("inventory-discrepancy", self.body(ref), key=self.manager, status=403)
        self.fx.call("inventory-discrepancy", self.body(ref), status=403)
        self.fx.call("grant", {"id":ref["source"], "user":"manager"}, key=self.fx.reader)
        self.fx.call("accept", {"id":ref["source"]}, key=self.manager)
        result = self.fx.call("inventory-discrepancy", self.body(ref), key=self.manager)
        self.assertEqual(result["expected"],14)
        self.fx.call("inventory-discrepancy", self.body(ref,store=self.other), key=self.manager, status=403)
        self.fx.call("inventory-discrepancy", self.body(ref), key=self.fx.outsider, status=403)
        self.fx.call("revoke", {"id":ref["source"],"user":"manager"}, key=self.fx.reader)
        self.fx.call("inventory-discrepancy", self.body(ref), key=self.manager, status=403)

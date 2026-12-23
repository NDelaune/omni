"""Forecast review through Omni's authenticated WSGI request entry point."""
import contextlib
from datetime import date,timedelta
import unittest

import inventory
import store
import test_inventory_movement


class Forecast(unittest.TestCase):
    def setUp(self):
        self.fx = test_inventory_movement.MovementLedger()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.today = date.today()

    def d(self, ago):
        return (self.today-timedelta(days=ago)).isoformat()

    def query(self, key=None, status=200, **changes):
        return self.fx.fx.call("inventory-forecast", {
            "store":self.fx.site,"sku":"0007","start":self.d(14),"end":self.d(1),
            "lead_days":7,"buffer_days":3,"complete":True,"available":True,
            "count_current":True,**changes},key=key,status=status)

    def prepare(self, *, count_day=None):
        self.fx.count("count.csv",count_day or self.d(0),3)
        ref=self.fx.movements("movement.csv",[
            f"{self.d(10)},s1,sale,4",f"{self.d(3)},s2,sale,10",
            f"{self.d(4)},r1,receipt,60",f"{self.d(6)},t1,transfer_out,8",
            f"{self.d(2)},r2,return_in,2"])
        self.fx.approve(ref)

    def test_estimate_is_exact_read_only_and_gross_sales_only(self):
        self.prepare()
        with contextlib.closing(store.connect(self.fx.fx.db)) as db:
            before=[db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("inventory_batches","inventory_movements","audit")]
        result=self.query(key=self.fx.manager)
        self.assertEqual(result["status"],"estimate")
        self.assertEqual((result["sku"],result["on_hand"],result["sales_units"],result["sales_per_day"]),
                         ("0007",3,14,"1.00"))
        self.assertEqual((result["target_units"],result["lead_demand_units"],result["suggested_order_units"]),
                         (10,7,7))
        self.assertEqual((result["prior_week_sales"],result["recent_week_sales"],result["stock_days_estimate"]),
                         (4,10,"3.00"))
        self.assertEqual(result["movement_rows"],5)
        self.assertTrue(any("spike" in f for f in result["flags"]))
        self.assertTrue(any("Transfers" in f for f in result["flags"]))
        self.assertTrue(any("lead time" in f for f in result["flags"]))
        with contextlib.closing(store.connect(self.fx.fx.db)) as db:
            self.assertEqual(before,[db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("inventory_batches","inventory_movements","audit")])

    def test_missing_attestation_stale_history_and_unknown_item_withhold_estimate(self):
        self.prepare()
        for updates in ({"available":False},{"complete":False},{"count_current":False},
                        {"start":self.d(15),"end":self.d(2)},{"sku":"7"}):
            with self.subTest(updates=updates):
                r=self.query(**updates)
                self.assertEqual(r["status"],"unknown")
                self.assertIsNone(r["suggested_order_units"])
                self.assertTrue(r["reasons"])
        for updates in ({"start":self.d(13)},{"lead_days":True},{"buffer_days":31},
                        {"end":"2026-02-30"},{"sku":" 0007"}):
            with self.subTest(updates=updates):
                self.query(status=400,**updates)

    def test_stale_physical_count_and_ambiguous_today_count(self):
        self.prepare(count_day=self.d(1))
        self.assertEqual(self.query()["status"],"unknown")
        self.fx.count("count-today.csv",self.d(0),3)
        self.assertEqual(self.query()["status"],"estimate")
        self.fx.count("count-duplicate.csv",self.d(0),4)
        r=self.query()
        self.assertEqual(r["status"],"unknown")
        self.assertIsNone(r["on_hand"])
        self.assertIsNone(r["suggested_order_units"])

    def test_no_sales_and_same_day_movement_abstain(self):
        self.fx.count("today.csv",self.d(0),3)
        ref=self.fx.movements("receipts.csv",[f"{self.d(2)},r1,receipt,20"])
        self.fx.approve(ref)
        r=self.query()
        self.assertEqual(r["status"],"unknown")
        self.assertEqual(r["sales_units"],0)
        self.assertIsNone(r["suggested_order_units"])
        self.fx.approve(self.fx.movements("ambiguous.csv",[f"{self.d(0)},s1,sale,1"]))
        r=self.query()
        self.assertEqual(r["status"],"unknown")
        self.assertIsNone(r["sales_units"])
        self.assertIn("movement is recorded today",r["reasons"][0])

    def test_roles_and_access_revocation(self):
        self.prepare()
        self.query(key=self.fx.fx.reader,status=403)
        self.query(key=self.fx.fx.outsider,status=403)
        self.query(key=self.fx.manager,store=self.fx.other,status=403)
        self.assertEqual(self.query(key=self.fx.manager)["status"],"estimate")
        with contextlib.closing(store.connect(self.fx.fx.db)) as db, db:
            inventory.set_store_access(db,("acme","owner"),self.fx.site,"manager",None)
        self.query(key=self.fx.manager,status=403)

    def test_void_count_never_used(self):
        self.prepare()
        with contextlib.closing(store.connect(self.fx.fx.db)) as db, db:
            batch=db.execute("SELECT id FROM inventory_batches WHERE store_id=?",(self.fx.site,)).fetchone()[0]
            db.execute("INSERT INTO inventory_voids(batch_id,store_id,actor,reason,voided_at) VALUES(?,?,?,?,?)",
                       (batch,self.fx.site,"owner","Fictional correction",store.now()))
        r=self.query()
        self.assertIsNone(r["on_hand"])
        self.assertIsNone(r["suggested_order_units"])
        self.assertEqual(r["status"],"unknown")

    def test_fractional_rate_rounds_whole_unit_target_up(self):
        self.fx.count("today.csv",self.d(0),1)
        self.fx.approve(self.fx.movements("sales.csv",[
            f"{self.d(5)},s1,sale,2",f"{self.d(4)},s2,sale,2",f"{self.d(1)},s3,sale,1"]))
        r=self.query(lead_days=3,buffer_days=1)
        self.assertEqual((r["sales_per_day"],r["lead_demand_units"],r["target_units"],
                          r["suggested_order_units"]),("0.36",2,2,1))


if __name__=="__main__":
    unittest.main()

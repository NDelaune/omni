import base64
import importlib
import unittest

from extract import extract

workspace = importlib.import_module("test_workspace")


class StructuredImport(unittest.TestCase):
    def test_import_maps_exact_ids_and_traces_original_records(self):
        fixture = workspace.Workspace()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        orders = b'[{"supplier":"Cove Sample","po":"PO-8","line":"10","sku":"00007","quantity":12.10,"unit":"each"}]'
        receipts = b'<records><record><supplier>Cove Sample</supplier><po>PO-8</po><line>10</line><sku>00007</sku><event>S1</event><quantity>5.10</quantity><unit>each</unit><warehouse>East</warehouse></record></records>'
        scope = {"start": "2026-10-01", "end": "2026-10-31", "warehouses": ["East"]}
        fixture.call("close-scope", scope)
        for name, raw, role in (("orders.json", orders, "orders"), ("receipts.xml", receipts, "receipts")):
            payload = {"name": name, "data": base64.b64encode(raw).decode()}
            table = fixture.call("preview", payload)["tables"][0]
            self.assertEqual(table["count"], 2)
            labels = table["rows"][0]["values"]
            self.assertEqual(table["rows"][1]["values"][labels.index("sku")], "00007")
            config = dict(role=role, table=table["name"], header=0, end=2,
                          columns={k: i for i, k in enumerate(labels)})
            if role == "receipts":
                config["receipt_scope"] = scope
            result = fixture.call("import", {**payload, "base": None, "config": config})
            again = fixture.call("import", {**payload, "base": result['version'], "config": config})
            self.assertEqual(again, result)
            source = next(s for s in fixture.call("workspace")["sources"] if s["name"] == name)
            self.assertEqual(fixture.call(f"source/{source['id']}/original"), raw)
        report = fixture.call("export")
        line = report["lines"][0]
        self.assertEqual((line["sku"], line["ordered"], line["received"], line["outstanding"]),
                         ("00007", "12.10", "5.10", "7.00"))
        self.assertEqual([(e["source"], e["location"]) for e in line["evidence"]],
                         [("orders.json", "Record 1"), ("receipts.xml", "Record 1")])

    def test_sparse_flat_records_keep_header_order_and_decimal_text(self):
        table = extract("sample.json",b'[{"id":"0007","price":1.2300},{"id":"0008","active":true}]')[0]
        self.assertEqual([r["values"] for r in table["rows"]],
                         [["id","price","active"],["0007","1.2300",""],["0008","","true"]])

    def test_unsupported_structures_do_not_silently_flatten(self):
        cases = (
            ("x.json", b'{"id":"1"}'),
            ("x.json", b'[{"id":"1","id":"2"}]'),
            ("x.json", b'[{"id":"1","ID":"2"}]'),
            ("x.json", b'[{"id":{"nested":true}}]'),
            ("x.json", b'[{"id":NaN}]'),
            ("x.xml", b'<records><record><id><value>1</value></id></record></records>'),
            ("x.xml", b'<records><record><id>1</id><id>2</id></record></records>'),
        )
        for name, raw in cases:
            with self.subTest(name=name, raw=raw), self.assertRaises(ValueError):
                extract(name, raw)

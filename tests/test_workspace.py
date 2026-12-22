import base64
import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import app
import store
from extract import extract


class Workspace(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "workspace.db"
        self.api = app.Application(self.db, "http://localhost")
        with contextlib.closing(store.connect(self.db)) as db, db:
            self.owner, self.reader, self.outsider = [
                store.issue(db, *u)
                for u in [
                    ("acme", "owner"),
                    ("acme", "reader"),
                    ("elsewhere", "reader"),
                ]
            ]

    def call(self, path, body=None, key=None, status=200, host="localhost"):
        data = json.dumps(body).encode()
        env = {
            "HTTP_HOST": host,
            "HTTP_AUTHORIZATION": "Bearer " + (self.owner if key is None else key),
            "PATH_INFO": "/api/" + path,
            "REQUEST_METHOD": "GET" if body is None else "POST",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(data)),
        }
        env["wsgi.input"] = io.BytesIO(data)
        response = []
        payload = b"".join(self.api(env, lambda s, h: response.append((s, dict(h)))))
        self.assertEqual(int(response[0][0][:3]), status, payload[:300])
        return (
            json.loads(payload)
            if response[0][1]["Content-Type"] == "application/json"
            else payload
        )

    def sample(self):
        self.call("sample", {})
        return self.call("workspace")

    def test_work_assistant_routes_and_access(self):
        self.assertEqual(len(self.call("work-assistant")["templates"]), 4)
        self.call("work-assistant", key="invalid-key", status=403)
        job = self.call("work-assistant/propose", {"template": "daily"})
        self.assertEqual(job["status"], "pending")
        self.assertEqual(self.call("work-assistant", key=self.reader)["jobs"], [])
        decision = {"id": job["id"], "decision": "approve"}
        self.call("work-assistant/decide", decision, self.reader, status=403)
        result = self.call("work-assistant/decide", decision)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["sections"]), 3)
        self.call("work-assistant/decide", decision, status=400)
        self.assertNotIn("sections", self.call("work-assistant")["jobs"][0])
        self.call("work-assistant/propose", {"template": "shell"}, status=400)

    def test_work_assistant_rejects_changed_evidence(self):
        job = self.call("work-assistant/propose", {"template": "catalog"})
        self.sample()
        result = self.call("work-assistant/decide", {"id": job["id"], "decision": "approve"})
        self.assertEqual(result["status"], "stale")
        self.assertNotIn("sections", result)

    def test_work_assistant_request_boundaries_and_new_source(self):
        self.call("work-assistant", host="not-localhost", status=403)
        job = self.call("work-assistant/propose", {"template": "catalog"})
        with contextlib.closing(store.connect(self.db)) as db, db:
            table = {"name": "CSV", "hidden": False, "rows": [
                {"values": ["sku"], "excluded": ""},
                {"values": ["ABC"], "excluded": ""}]}
            store.publish(db, ("acme", "owner"), "new.csv", b"sku\nABC", [table],
                          {"role": "reference", "table": "CSV", "columns": {},
                           "header": 0, "end": 2}, None)
        decision = {"id": job["id"], "decision": "approve"}
        self.assertEqual(self.call("work-assistant/decide", decision)["status"], "stale")
        other = self.call("work-assistant/propose", {"template": "catalog"}, self.reader)
        with contextlib.closing(store.connect(self.db)) as db, db:
            store.revoke_key(db, "acme", "reader")
        self.call("work-assistant/decide", {"id": other["id"], "decision": "approve"},
                  self.reader, status=403)

    def test_work_assistant_concurrent_decision(self):
        job = self.call("work-assistant/propose", {"template": "catalog"})
        payload = json.dumps({"id": job["id"], "decision": "approve"}).encode()
        gate = Barrier(2, timeout=10)

        def approve():
            env = {"HTTP_HOST": "localhost", "HTTP_AUTHORIZATION": "Bearer " + self.owner,
                   "PATH_INFO": "/api/work-assistant/decide", "REQUEST_METHOD": "POST",
                   "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(payload)),
                   "wsgi.input": io.BytesIO(payload)}
            status = []
            gate.wait()
            result = json.loads(b"".join(self.api(env, lambda s, h: status.append(int(s[:3])))))
            return status[0], result

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: approve(), range(2)))
        self.assertEqual(sorted(code for code, _ in responses), [200, 400])
        self.assertEqual(next(body for code, body in responses if code == 200)["status"], "completed")
        with contextlib.closing(store.connect(self.db)) as db:
            count = db.execute("SELECT count(*) FROM audit WHERE action='work-assistant-completed'").fetchone()[0]
        self.assertEqual(count, 1)

    def test_three_file_acceptance_and_reimport(self):
        w = self.sample()
        before = w["report"]
        alias = next(i for i in before["issues"] if i.get("alias"))
        self.assertIsNone(before["lines"][0]["outstanding"])
        preview = self.call("alias-preview", alias)
        self.assertEqual(preview["lines"][0]["outstanding"], "24")
        self.assertIsNone(self.call("workspace")["report"]["lines"][0]["outstanding"])
        report = self.call("alias-confirm", alias)
        self.assertEqual(report["lines"][0]["received"], "96")
        self.assertEqual(len(report["lines"][0]["evidence"]), 4)
        self.assertEqual([l["outstanding"] for l in report["lines"]], ["24", None, "0"])
        self.assertEqual(
            (report["sales"][0]["sold"], report["sales"][0]["returned"]), ("18", "2")
        )
        for s in w["sources"]:
            raw = (app.ROOT / "examples" / s["name"]).read_bytes()
            upload = {"name": s["name"], "data": base64.b64encode(raw).decode()}
            prev = self.call("preview", upload)
            self.assertEqual(
                self.call(
                    "import", {**upload, "config": s["config"], "base": prev["base"]}
                )["version"],
                s["version"],
            )
        self.assertEqual(self.call("workspace")["report"]["lines"], report["lines"])
        self.assertEqual(self.call("export")["sales"], report["sales"])

    def test_access_revocation_delete_and_restore(self):
        w = self.sample()
        for s in w["sources"]:
            self.call("grant", {"id": s["id"], "user": "reader"})
            self.call("source/" + str(s["id"]), key=self.reader, status=403)
            self.call("accept", {"id": s["id"]}, self.reader)
        self.assertEqual(
            len(self.call("workspace", key=self.reader)["report"]["lines"]), 3
        )
        self.assertFalse(self.call("export", key=self.outsider)["sources"])
        self.call("snapshot", {}, self.reader)
        self.assertTrue(self.call("history", key=self.reader))
        s = w["sources"][0]
        self.call("revoke", {"id": s["id"], "user": "reader"})
        self.assertFalse(self.call("export", key=self.reader)["lines"])
        self.assertFalse(self.call("history", key=self.reader))
        self.call(
            f"source/{s['id']}/original/{s['version']}", key=self.reader, status=403
        )
        restored = Path(self.temp.name) / "restored.sqlite"
        with (
            contextlib.closing(store.connect(self.db)) as src,
            contextlib.closing(store.connect(restored)) as dest,
        ):
            src.backup(dest)
        self.api = app.Application(restored, "http://localhost")
        self.assertEqual(
            self.call("workspace")["report"]["lines"], w["report"]["lines"]
        )
        self.assertFalse(self.call("export", key=self.reader)["lines"])
        with contextlib.closing(store.connect(restored)) as db:
            self.assertTrue(
                db.execute(
                    "SELECT count(*) FROM audit WHERE action='revoke'"
                ).fetchone()[0]
            )
        self.call("delete", {"id": s["id"]})
        self.assertFalse(self.call("export")["lines"])

    def test_stale_refresh_and_historical_original(self):
        s = self.sample()["sources"][1]
        self.call("preview", {"name": s["name"], "data": "eA=="}, status=400)
        self.assertTrue(self.call("workspace")["sources"][1]["warning"])
        self.assertIsNone(self.call("workspace")["report"]["lines"][2]["outstanding"])
        data = (app.ROOT / "examples" / s["name"]).read_bytes()
        upload = {
            "name": s["name"],
            "data": base64.b64encode(data).decode(),
            "config": {**s["config"], "complete": False},
            "base": s["version"],
        }
        v = self.call("import", upload)["version"]
        self.assertNotEqual(v, s["version"])
        self.assertIsNone(self.call("workspace")["report"]["lines"][2]["outstanding"])
        self.assertEqual(self.call(f"source/{s['id']}/original/{s['version']}"), data)
        self.call(
            "import",
            {**upload, "config": {**s["config"], "coverage": "stale client"}},
            status=400,
        )

    def test_scoped_receipts_combine_without_conflating_periods(self):
        scope = {
            "start": "2026-12-01",
            "end": "2026-12-31",
            "warehouses": ["East", "West"],
        }
        self.call("close-scope", scope)
        w = self.sample()
        self.assertFalse(w["report"]["receipt_coverage"]["complete"])
        receipt = w["sources"][1]
        raw = (app.ROOT / "examples" / receipt["name"]).read_bytes()
        self.call(
            "import",
            {
                "name": receipt["name"],
                "base": receipt["version"],
                "data": base64.b64encode(raw).decode(),
                "config": {
                    **receipt["config"],
                    "receipt_scope": {**scope, "warehouses": ["East"]},
                },
            },
        )
        current = self.call("workspace")["report"]
        self.assertEqual(current["receipt_coverage"]["missing"], ["West"])
        self.assertIsNone(current["lines"][2]["outstanding"])
        # An attested, empty West export is valid evidence of zero receipt events.
        data = b"supplier,po,line,sku,event,quantity,unit,warehouse\n"
        tables = extract("west.csv", data)
        cfg = app.defaults(tables[0], "receipts")
        upload = {
            "name": "west.csv",
            "base": None,
            "data": base64.b64encode(data).decode(),
        }

        def publish_west(base, start):
            return self.call(
                "import",
                {
                    **upload,
                    "base": base,
                    "config": {
                        **cfg,
                        "receipt_scope": {
                            **scope,
                            "start": start,
                            "warehouses": ["west"],
                        },
                    },
                },
            )["version"]

        version = publish_west(None, "2026-11-30")
        current = self.call("export")
        self.assertFalse(current["receipt_coverage"]["complete"])
        self.assertEqual(
            current["receipt_coverage"]["problems"][0]["source"], "west.csv"
        )
        publish_west(version, scope["start"])
        report = self.call("export")
        self.assertEqual(report["lines"][2]["outstanding"], "0")
        self.assertEqual(report["receipt_coverage"]["covered"], ["East", "West"])
        east, west = report["receipt_coverage"]["warehouses"]
        self.assertEqual((east["status"], west["status"]), ("export_received", "zero_confirmed"))
        self.assertEqual(west["evidence"][0]["source"], "west.csv")
        from openpyxl import load_workbook

        book = load_workbook(io.BytesIO(self.call("workbook")), read_only=True)
        self.assertEqual(book["Receipt coverage"]["E2"].value, "East, West")
        self.assertTrue(book["Receipt coverage"]["G2"].value)
        self.assertEqual(book["Warehouse evidence"]["B3"].value, "zero_confirmed")
        book.close()
        self.call("snapshot", {})
        self.assertEqual(self.call("history")[0]["receipt_coverage"]["expected"], scope)
        self.assertIsNone(
            self.call("workspace", key=self.reader)["report"]["receipt_coverage"][
                "expected"
            ]
        )
        self.call("delete", {"id": self.call("workspace")["sources"][-1]["id"]})
        self.assertEqual(
            self.call("workspace")["report"]["receipt_coverage"]["missing"], ["West"]
        )

    def test_receipt_exports_require_actual_warehouse_evidence(self):
        scope = {"start": "2026-12-01", "end": "2026-12-31", "warehouses": ["East", "West"]}
        self.call("close-scope", scope)
        self.sample()
        self.call("delete", {"id": self.call("workspace")["sources"][1]["id"]})
        header = b"supplier,po,line,sku,event,quantity,unit,warehouse\n"
        row = b"Northline Supply,PO-1048,10,00042,event-new,12,unit,East\n"

        def publish(name, content, warehouses, **overrides):
            data = header + content
            config = app.defaults(extract(name, data)[0], "receipts")
            config.update(receipt_scope={**scope, "warehouses": warehouses}, **overrides)
            return self.call("import", {
                "name": name, "base": None,
                "data": base64.b64encode(data).decode(), "config": config,
            })

        publish("combined.csv", row, ["East", "West"])
        report = self.call("export")
        east, west = report["receipt_coverage"]["warehouses"]
        self.assertEqual((east["status"], west["status"]), ("export_received", "missing"))
        self.assertFalse(report["receipt_coverage"]["complete"])
        self.assertTrue(all(l["outstanding"] is None for l in report["lines"]))

        publish("cropped.csv", row.replace(b"East", b"West"), ["West"], end=1)
        report = self.call("export")
        self.assertEqual(report["receipt_coverage"]["missing"], ["West"])
        self.assertIn("full receipt export", report["receipt_coverage"]["problems"][0]["reason"])

        publish("east-empty.csv", b"", ["East"])
        report = self.call("export")
        self.assertEqual(report["receipt_coverage"]["warehouses"][0]["status"], "conflicting")
        self.assertFalse(report["receipt_coverage"]["complete"])
        self.assertTrue(all(l["outstanding"] is None for l in report["lines"]))

    def test_reject_invalid_period_and_inconsistent_receipt_rows(self):
        self.call(
            "close-scope",
            {"start": "2026-02-30", "end": "2026-03-01", "warehouses": ["East"]},
            status=400,
        )
        receipt = self.sample()["sources"][1]
        raw = (app.ROOT / "examples" / receipt["name"]).read_bytes()
        self.call(
            "import",
            {
                "name": receipt["name"],
                "base": receipt["version"],
                "data": base64.b64encode(raw).decode(),
                "config": {
                    **receipt["config"],
                    "receipt_scope": {
                        "start": "2026-12-01",
                        "end": "2026-12-31",
                        "warehouses": ["West"],
                    },
                },
            },
            status=400,
        )
        self.assertEqual(
            self.call("workspace")["sources"][1]["version"], receipt["version"]
        )

    def test_authentication_and_origin(self):
        self.call("workspace", key="invalid", status=403)
        self.call("workspace", host="elsewhere.example", status=403)

    def test_docx_split_identifier_and_pdf(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl><w:tr><w:tc><w:p><w:r><w:t>000</w:t></w:r><w:r><w:t>42</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>',
            )
        self.assertEqual(
            extract("order.docx", buf.getvalue())[0]["rows"][0]["values"], ["00042"]
        )
        from pypdf import PdfWriter

        pdf = PdfWriter()
        pdf.add_blank_page(100, 100)
        out = io.BytesIO()
        pdf.write(out)
        self.assertEqual(
            extract("pages.pdf", out.getvalue())[0]["rows"][1]["location"], "Page 1"
        )

    def test_hidden_subtotal_formula_and_padded_sku(self):
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        for row in [
            ["sku", "quantity"],
            [42, 10],
            ["Hidden", 11],
            ["Subtotal", 21],
            ["Formula", "=1+2"],
        ]:
            ws.append(row)
        ws["A2"].number_format = "00000"
        ws.row_dimensions[3].hidden = True
        buf = io.BytesIO()
        wb.save(buf)
        rows = extract("test.xlsx", buf.getvalue())[0]["rows"]
        self.assertEqual(rows[1]["values"][0], "00042")
        self.assertEqual(
            [r["excluded"] for r in rows[2:]],
            ["Hidden row", "Subtotal or total label", "Formula result unavailable"],
        )

    def test_alias_collision(self):
        self.sample()
        s = self.call("workspace")["sources"][0]
        data = (
            app.ROOT / "examples" / s["name"]
        ).read_bytes() + b"\nNorthline Supply,PO-1049,1,W-42,1,each,,Second product\n"
        self.call(
            "import",
            {
                "name": s["name"],
                "base": s["version"],
                "config": {**s["config"], "end": 5},
                "data": base64.b64encode(data).decode(),
            },
        )
        issue = next(
            i for i in self.call("workspace")["report"]["issues"] if i.get("alias")
        )
        self.call("alias-confirm", issue, status=400)

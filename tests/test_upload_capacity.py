"""Exact 10 MiB synthetic upload, safe output and overflow acceptance."""
import base64
import io
import unittest
from openpyxl import load_workbook
import app
import document_converter
import extract
import security_controls
import sql_snapshot
import transform_studio
from scripts import approved_feed_runner
import test_workspace


class UploadCapacity(unittest.TestCase):
    def test_upload_limit_not_export_or_scheduled_feed_limit(self):
        self.assertEqual(extract.MAX_FILE,10*1024*1024)
        self.assertEqual(security_controls.MAX_BODY,14*1024*1024)
        self.assertEqual(document_converter.MAX_FILE,5*1024*1024)
        self.assertEqual(transform_studio.MAX_FILE,5*1024*1024)
        self.assertEqual(sql_snapshot.MAX_FILE,5*1024*1024)
        self.assertEqual(approved_feed_runner.MAX_FILE,5*1024*1024)

    def test_exact_large_source_and_compatible_conversion(self):
        fixture=test_workspace.Workspace()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        header=b"sku,notes,quantity\\n"
        header=header.replace(b"\\n",b"\n")
        q,r=divmod(extract.MAX_FILE-len(header),10000)
        pieces=[header]
        expected=[]
        for i in range(1,10001):
            sku=f"{i:08}"
            target=q+(i<=r)
            note="x"*(target-len(sku)-5)
            row=[sku,note,"12"]
            pieces.append((",".join(row)+"\n").encode())
            if i<=1000: expected.append(row)
        raw=b"".join(pieces)
        self.assertEqual(len(raw),extract.MAX_FILE)
        payload={"name":"capacity.csv","data":base64.b64encode(raw).decode()}
        src=fixture.call("batch-import",payload)
        original=f"source/{src['source_id']}/original/{src['version']}"
        self.assertEqual(fixture.call(original),raw)
        body={"source":src["source_id"],"version":src["version"],"table":"Records",
              "header":1,"end":1001,"format":"xlsx"}
        pre=fixture.call("document-converter-preview",body)
        self.assertEqual(pre["rows"],1000)
        data=fixture.call("document-converter-download",{**body,"receipt":pre["receipt"],"confirm":True})
        book=load_workbook(io.BytesIO(data),read_only=True)
        try:self.assertEqual([list(row) for row in book.active.values],[["sku","notes","quantity"],*expected])
        finally:book.close()
        fixture.call("document-converter-preview",{**body,"end":10001},status=400)
        fixture.call("batch-import",{"name":"too-big.csv","data":base64.b64encode(raw+b"\n").decode()},status=400)
        self.assertEqual(fixture.call(original),raw)

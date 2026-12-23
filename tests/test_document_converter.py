"""Converter acceptance matrix through the authenticated browser API boundary."""
import base64
import contextlib
import csv
import io
import json
import sqlite3
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from openpyxl import Workbook, load_workbook
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

import app
import document_converter as converter
from extract import extract
import store
import test_workspace


HEAD=["sku","qty","note"]
ROWS=[["00042","7","A & <B> (C)"],["00003","2",""]]
SQL_ROWS=list(reversed(ROWS))


def workbook(rows=ROWS, formula=False, hidden=False):
    b=Workbook()
    b.active.append(HEAD)
    for r in rows: b.active.append(r)
    if formula: b.active["C2"]="=1+1"
    if hidden: b.active.row_dimensions[2].hidden=True
    out=io.BytesIO()
    b.save(out); b.close()
    return out.getvalue()


def docx():
    cell=lambda v: "<w:tc><w:p><w:r><w:t xml:space='preserve'>"+escape(v)+"</w:t></w:r></w:p></w:tc>"
    body="<w:tbl>"+"".join("<w:tr>"+"".join(cell(v) for v in r)+"</w:tr>" for r in [HEAD,*ROWS])+"</w:tbl>"
    doc="<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'><w:body>"+body+"</w:body></w:document>"
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w") as z: z.writestr("word/document.xml",doc)
    return out.getvalue()


def pdf():
    w=PdfWriter();p=w.add_blank_page(612,792)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Courier")})
    p[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream=DecodedStreamObject();stream.set_data(b"BT /F1 10 Tf 36 740 Td (Fictional reference 00042) Tj ET")
    p[NameObject("/Contents")]=w._add_object(stream)
    out=io.BytesIO();w.write(out)
    return out.getvalue()


class ConverterMatrix(unittest.TestCase):
    def workspace(self):
        fx=test_workspace.Workspace();fx.setUp()
        self.addCleanup(fx.doCleanups)
        return fx

    def import_raw(self,fx,name,raw,base=None):
        table=extract(name,raw)[0]
        cfg=app.defaults(table,"reference")
        version=fx.call("import",{"name":name,"data":base64.b64encode(raw).decode(),"base":base,"config":cfg})["version"]
        s=next(s for s in fx.call("workspace")["sources"] if s["name"]==name)
        return {"source":s["id"],"version":version,"table":table["name"],"header":1,"end":len(table["rows"])}

    def request_file(self,fx,body,key=None,status=200):
        raw=json.dumps(body).encode()
        environ={"HTTP_HOST":"localhost","HTTP_AUTHORIZATION":"Bearer "+(key or fx.owner),
                 "PATH_INFO":"/api/document-converter-download","REQUEST_METHOD":"POST",
                 "CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)}
        responses=[]
        result=b"".join(fx.api(environ,lambda s,h:responses.append((s,dict(h)))))
        self.assertEqual(int(responses[0][0][:3]),status,result[:300])
        if status==200:
            self.assertEqual(responses[0][1]["Content-Type"],converter.MEDIA[body["format"]])
            self.assertIn("attachment",responses[0][1]["Content-Disposition"])
        return result

    def convert(self,fx,ref,fmt,key=None):
        body={**ref,"format":fmt}
        report=fx.call("document-converter-preview",body,key=key)
        self.assertTrue(report["warnings"])
        self.assertGreater(report["preview_bytes"],0)
        return report,self.request_file(fx,{**body,"receipt":report["receipt"],"confirm":True},key)

    def independently_read(self,fmt,raw,headers,rows):
        if fmt in {"csv","tsv"}:
            expect=list(csv.reader(io.StringIO(raw.decode("utf-8"),newline=""),delimiter="," if fmt=="csv" else "\t"))
        elif fmt=="xlsx":
            b=load_workbook(io.BytesIO(raw),data_only=False)
            expect=[[c.value if c.value is not None else "" for c in row] for row in b.active.iter_rows()]
            self.assertTrue(all(c.data_type!="f" for row in b.active.iter_rows() for c in row))
            b.close()
        elif fmt=="json":
            records=json.loads(raw)
            expect=[list(records[0]),*[list(r.values()) for r in records]]
            self.assertTrue(all(isinstance(v,str) for r in records for v in r.values()))
        elif fmt=="xml":
            root=ET.fromstring(raw)
            self.assertEqual(root.tag,"records")
            fields=list(root[0])
            expect=[[f.tag for f in fields],*[[f.text or "" for f in entry] for entry in root]]
        elif fmt=="docx":
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                self.assertEqual(set(z.namelist()),{"[Content_Types].xml","_rels/.rels","word/document.xml"})
                w="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                tbl=ET.fromstring(z.read("word/document.xml")).find(w+"body").find(w+"tbl")
                expect=[["\n".join("".join(t.text or "" for t in p.iter(w+"t")) for p in cell.findall(w+"p"))
                         for cell in tr.findall(w+"tc")] for tr in tbl.findall(w+"tr")]
        elif fmt=="pdf":
            b=PdfReader(io.BytesIO(raw),strict=True)
            text="\n".join(p.extract_text() for p in b.pages)
            for value in [v for row in [headers,*rows] for v in row if v.strip()]:
                for part in value.split("\n"):
                    if part.strip(): self.assertIn(part.rstrip(),text)
            return
        else:
            # Write synthetic output only into a private disposable directory;
            # reopen read-only, with trusted_schema off, using the standard client.
            with self.subTest(database="read-only"), contextlib.ExitStack() as stack:
                import tempfile
                t=stack.enter_context(tempfile.TemporaryDirectory())
                p=Path(t)/"converted.sqlite";p.write_bytes(raw)
                conn=stack.enter_context(contextlib.closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)))
                conn.execute("PRAGMA trusted_schema=OFF")
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0],"ok")
                cursor=conn.execute("SELECT * FROM dataset ORDER BY rowid")
                self.assertEqual([d[0] for d in cursor.description],headers)
                expect=[headers,*[list(r) for r in cursor.fetchall()]]
                self.assertTrue(all(isinstance(v,str) for r in expect for v in r))
                self.assertEqual(conn.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall(),[("dataset",)])
        self.assertEqual(expect,[headers,*rows])

    def sql_fixture(self,fx):
        root=Path(fx.temp.name)
        p=root/"synthetic-readonly.sqlite";manifest=root/"approved-view.json"
        with contextlib.closing(sqlite3.connect(p)) as c,c:
            c.execute("CREATE TABLE items(sku TEXT, qty TEXT, note TEXT)")
            c.executemany("INSERT INTO items VALUES(?,?,?)",ROWS)
            c.execute("CREATE VIEW approved_items AS SELECT * FROM items")
        manifest.write_text(json.dumps({"driver":"sqlite","database":str(p),"view":"approved_items",
            "key":"sku","company":"acme","owner":"owner","snapshot":"sql-snapshot.csv","role":"reference"}),encoding="utf-8")
        subprocess.run([sys.executable,str(app.ROOT/"sql_snapshot.py"),str(manifest),"--db",str(fx.db)],check=True,capture_output=True,timeout=30)
        s=fx.call("workspace")["sources"][0]
        return {"source":s["id"],"version":s["version"],"table":"approved_items","header":1,"end":3}

    def test_all_compatible_input_and_output_formats(self):
        delimited=lambda sep: (sep.join(HEAD)+"\n"+ "\n".join(sep.join(r) for r in ROWS)+"\n").encode()
        xml="<records>"+"".join("<record>"+"".join("<"+h+">"+escape(v)+"</"+h+">" for h,v in zip(HEAD,r))+"</record>" for r in ROWS)+"</records>"
        sources={"csv":delimited(","),"tsv":delimited("\t"),"xlsx":workbook(),
                 "json":json.dumps([dict(zip(HEAD,r)) for r in ROWS]).encode(),
                 "xml":xml.encode(),"docx":docx(),"pdf":pdf(),"sql":None}
        for in_format,data in sources.items():
            with self.subTest(source=in_format):
                fx=self.workspace()
                if in_format=="sql":
                    ref=self.sql_fixture(fx); headers,rows=HEAD,SQL_ROWS
                else:
                    ref=self.import_raw(fx,"fixture."+in_format,data)
                    if in_format=="pdf":
                        headers=["Page","Text"]
                        rows=[["Page 1",PdfReader(io.BytesIO(data)).pages[0].extract_text()]]
                    else: headers,rows=HEAD,ROWS
                meta=fx.call("document-converter-describe",{"source":ref["source"],"version":ref["version"]})
                self.assertIn(ref["table"],[t["name"] for t in meta["tables"]])
                for out_format in converter.MEDIA:
                    with self.subTest(source=in_format,target=out_format):
                        report,out=self.convert(fx,ref,out_format)
                        self.assertEqual((report["headers"],report["sample"]),(headers,rows))
                        self.independently_read(out_format,out,headers,rows)
                self.assertEqual(len(fx.call("workspace")["sources"]),1)
                if data is not None:
                    self.assertEqual(fx.call(f"source/{ref['source']}/original"),data)

    def test_non_ascii_and_formula_literal_or_refusal(self):
        fx=self.workspace()
        headers=["Item Code","Note"]
        rows=[["00042","é & <tag>"],["00007","=1+1"]]
        raw=json.dumps([dict(zip(headers,r)) for r in rows],ensure_ascii=False).encode()
        ref=self.import_raw(fx,"literal.json",raw)
        for fmt in ("xlsx","json","docx","sqlite"):
            _,out=self.convert(fx,ref,fmt)
            self.independently_read(fmt,out,headers,rows)
        for fmt in ("csv","tsv","xml","pdf"):
            fx.call("document-converter-preview",{**ref,"format":fmt},status=400)

    def test_unsafe_delimited_even_with_space_or_fullwidth_prefix(self):
        for value in (" +1","-10","＠SUM(1)","\t=1"):
            with self.subTest(value=value):
                fx=self.workspace()
                ref=self.import_raw(fx,"danger.json",json.dumps([{"sku":"0007","text":value}]).encode())
                fx.call("document-converter-preview",{**ref,"format":"csv"},status=400)
                fx.call("document-converter-preview",{**ref,"format":"tsv"},status=400)

    def test_unsupported_formula_hidden_rows_and_scan_blocked(self):
        for raw in (workbook(formula=True),workbook(hidden=True)):
            fx=self.workspace()
            ref=self.import_raw(fx,"with-special.xlsx",raw)
            fx.call("document-converter-preview",{**ref,"format":"json"},status=400)
        fx=self.workspace()
        writer=PdfWriter();writer.add_blank_page(612,792)
        out=io.BytesIO();writer.write(out)
        ref=self.import_raw(fx,"scan.pdf",out.getvalue())
        fx.call("document-converter-preview",{**ref,"format":"json"},status=400)

    def test_scope_receipt_access_and_stale_revision(self):
        fx=self.workspace()
        ref=self.import_raw(fx,"data.csv",b"sku,qty\n00042,7\n00003,2\n")
        body={**ref,"format":"xlsx"}
        fx.call("document-converter-preview",body,key=fx.reader,status=403)
        fx.call("document-converter-preview",body,key=fx.outsider,status=403)
        fx.call("grant",{"id":ref["source"],"user":"reader"})
        fx.call("accept",{"id":ref["source"]},key=fx.reader)
        p=fx.call("document-converter-preview",body,key=fx.reader)
        self.request_file(fx,{**body,"receipt":p["receipt"],"confirm":True},key=fx.reader)
        self.request_file(fx,{**body,"receipt":p["receipt"],"confirm":True},key=fx.owner,status=400)
        self.request_file(fx,{**body,"receipt":p["receipt"],"confirm":False},key=fx.reader,status=400)
        self.request_file(fx,{**body,"format":"json","receipt":p["receipt"],"confirm":True},key=fx.reader,status=400)
        self.request_file(fx,{**body,"end":2,"receipt":p["receipt"],"confirm":True},key=fx.reader,status=400)
        fx.call("revoke",{"id":ref["source"],"user":"reader"})
        self.request_file(fx,{**body,"receipt":p["receipt"],"confirm":True},key=fx.reader,status=403)
        own=fx.call("document-converter-preview",body)
        self.import_raw(fx,"data.csv",b"sku,qty\n00042,8\n00003,2\n",base=ref["version"])
        self.request_file(fx,{**body,"receipt":own["receipt"],"confirm":True},status=400)

    def test_explicit_range_and_other_sheet_warning(self):
        fx=self.workspace();b=Workbook()
        b.active.title="First";b.active.append(["sku"]);b.active.append(["0001"])
        alt=b.create_sheet("Second");alt.append(["sku"]);alt.append(["0002"]);alt.append(["0003"])
        hidden=b.create_sheet("Hidden");hidden.sheet_state="hidden";hidden.append(["sku"]);hidden.append(["not included"])
        out=io.BytesIO();b.save(out);b.close()
        ref=self.import_raw(fx,"sections.xlsx",out.getvalue())
        meta=fx.call("document-converter-describe",{"source":ref["source"],"version":ref["version"]})
        self.assertEqual([t["name"] for t in meta["tables"]],["First","Second"])
        report,_=self.convert(fx,{**ref,"table":"Second","end":2},"json")
        self.assertEqual(report["sample"],[["0002"]])
        self.assertTrue(any("other imported rows" in w for w in report["warnings"]))
        fx.call("document-converter-preview",{**ref,"table":"Hidden","format":"json"},status=400)

    def test_ten_thousand_rows_exact_and_overflow_rejected(self):
        from transform_studio import checked
        fx=self.workspace()
        rows=[[f"{i:08}",str(i%13),"Practice"] for i in range(1,10002)]
        raw=("sku,qty,note\n"+"\n".join(",".join(r) for r in rows)+"\n").encode()
        ref=self.import_raw(fx,"row-boundary.csv",raw)
        fx.call("document-converter-preview",{**ref,"format":"xlsx"},status=400)
        actual,output=self.convert(fx,{**ref,"end":10001},"xlsx")
        self.assertEqual(actual["rows"],10000)
        self.independently_read("xlsx",output,HEAD,rows[:10000])
        # Only conversion changes; the transformation studio and cell caps do not.
        with self.assertRaises(ValueError):
            checked(HEAD,rows[:5001])
        with self.assertRaises(ValueError):
            checked(["a","b","c","d","e"],[["x"]*5 for _ in range(10000)],max_rows=10000)

    def test_ragged_rows_rejected_and_pdf_width_limit(self):
        fx=self.workspace()
        ref=self.import_raw(fx,"ragged.csv",b"a,b\ntext\n")
        fx.call("document-converter-preview",{**ref,"format":"json"},status=400)
        ref=self.import_raw(fx,"too-wide.csv",("a,b\n"+"X"*100+",q\n").encode())
        fx.call("document-converter-preview",{**ref,"format":"pdf"},status=400)


if __name__=="__main__":
    unittest.main()

"""Independent HTTP conversion acceptance: eight fictional inputs x eight outputs."""
import base64
import contextlib
import csv
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree as ET

from openpyxl import Workbook, load_workbook
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import store
from scripts.verify_candidate import api, request, local_server, available_port, check

TARGETS = ("csv", "tsv", "xlsx", "json", "xml", "docx", "pdf", "sqlite")
HEAD = ["sku", "description", "quantity"]
ROWS = [["00042", 'Blue, "small" & (box)', "12"], ["00043", "Green clip", "3"]]
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def text_table(delimiter):
    out = io.StringIO(newline="")
    csv.writer(out, delimiter=delimiter).writerows([HEAD, *ROWS])
    return out.getvalue().encode("utf-8")


def xlsx_fixture():
    book = Workbook()
    sheet = book.active
    sheet.title = "Practice"
    for row in [HEAD, *ROWS]:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    book.close()
    return buffer.getvalue()


def xml_fixture():
    root = ET.Element("records")
    for row in ROWS:
        item = ET.SubElement(root,"record")
        for key, val in zip(HEAD,row):
            ET.SubElement(item,key).text=val
    return ET.tostring(root, encoding="utf-8")


def docx_fixture():
    # Construct an independent minimal document; no use of converter writer.
    root = ET.Element(W+"document")
    body = ET.SubElement(root,W+"body")
    table = ET.SubElement(body,W+"tbl")
    for row in [HEAD,*ROWS]:
        tr = ET.SubElement(table,W+"tr")
        for value in row:
            tc=ET.SubElement(tr,W+"tc")
            p=ET.SubElement(tc,W+"p")
            r=ET.SubElement(p,W+"r")
            ET.SubElement(r,W+"t").text=value
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml",ET.tostring(root,encoding="utf-8"))
        z.writestr("[Content_Types].xml", b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    return out.getvalue()


def pdf_fixture():
    writer=PdfWriter()
    page=writer.add_blank_page(612,792)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),
        NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream=DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 42 720 Td (Fictional note 00042) Tj ET")
    page[NameObject("/Contents")]=writer._add_object(stream)
    out=io.BytesIO();writer.write(out)
    return out.getvalue()


def machine_rows(raw,fmt):
    if fmt in {"csv","tsv"}:
        return list(csv.reader(io.StringIO(raw.decode("utf-8")),delimiter="," if fmt=="csv" else "\t"))
    if fmt=="xlsx":
        book=load_workbook(io.BytesIO(raw),read_only=True,data_only=False)
        try:
            cells=list(book.active.iter_rows())
            check(not any(cell.data_type=="f" for row in cells for cell in row),"Export contains a formula.")
            return [[cell.value if cell.value is not None else "" for cell in row] for row in cells]
        finally:
            book.close()
    if fmt=="json":
        result=json.loads(raw)
        keys=list(result[0])
        return [keys,*[[row[k] for k in keys] for row in result]]
    if fmt=="xml":
        root=ET.fromstring(raw)
        keys=[v.tag for v in root[0]]
        return [keys,*[[v.text or "" for v in row] for row in root]]
    if fmt=="docx":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            body=ET.fromstring(z.read("word/document.xml"))
        return [["\n".join("".join(t.text or "" for t in p.iter(W+"t")) for p in c.findall(W+"p"))
                  for c in tr.findall(W+"tc")] for tr in body.iter(W+"tr")]
    if fmt=="sqlite":
        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(raw)
            db.execute("PRAGMA query_only=ON")
            check(db.execute("PRAGMA integrity_check").fetchone()==("ok",),"SQLite integrity failure.")
            cur=db.execute("SELECT * FROM dataset ORDER BY rowid")
            return [[d[0] for d in cur.description],*[list(row) for row in cur]]
    raise ValueError("Unsupported matrix target")


def verify_output(fmt,raw,expected):
    if fmt=="pdf":
        # The presentation file is not a machine-readable table: inspect its
        # actual rendered text stream with a separate reader, one row per line.
        reader=PdfReader(io.BytesIO(raw),strict=True)
        text="\n".join(p.extract_text() for p in reader.pages)
        for row in expected:
            check(all(v in text for v in row),"PDF is missing a selected value.")
        check("Omni converted data" in text,"PDF output title missing.")
    else:
        check(machine_rows(raw,fmt)==expected,f"{fmt} cell readback did not match the input.")


def run():
    paths={"csv":text_table(","),"tsv":text_table("\t"),"xlsx":xlsx_fixture(),
           "json":json.dumps([dict(zip(HEAD,r)) for r in ROWS]).encode(),
           "xml":xml_fixture(),"docx":docx_fixture(),"pdf":pdf_fixture()}
    rows=[]
    with tempfile.TemporaryDirectory(prefix="omni-converter-matrix-") as tmp:
        base=Path(tmp); target=base/"practice.sqlite3"; store.initialize(target)
        tokens={}
        with contextlib.closing(store.connect(target)) as db,db:
            for kind in (*paths,"sql"):
                tokens[kind]=store.issue(db,"Synthetic "+kind,"owner",ttl_days=1)
        sql=base/"input.sqlite3"
        with contextlib.closing(sqlite3.connect(sql)) as db,db:
            db.execute("CREATE TABLE items(sku TEXT,description TEXT,quantity TEXT)")
            db.executemany("INSERT INTO items VALUES(?,?,?)",ROWS)
            db.execute("CREATE VIEW approved_data AS SELECT * FROM items")
        manifest=base/"approved.json"
        manifest.write_text(json.dumps(dict(driver="sqlite",database=str(sql),view="approved_data",key="sku",
                      company="Synthetic sql",owner="owner",snapshot="sql-input.csv",role="reference")),encoding="utf-8")
        subprocess.run([sys.executable,str(ROOT/"scripts/sql_refresh_runner.py"),"--manifest",str(manifest),
                        "--db",str(target),"--state",str(base/"schedule.sqlite3"),"--interval-minutes","5"],
                        capture_output=True,check=True,timeout=30,cwd=ROOT)
        with local_server(target,available_port()) as root:
            for kind,token in tokens.items():
                if kind!="sql":
                    filename="fictional."+kind
                    args={"name":filename,"data":base64.b64encode(paths[kind]).decode("ascii")}
                    src=api(root,token,"batch-import",args)
                    source,version=src["source_id"],src["version"]
                else:
                    s=api(root,token,"workspace")["sources"][0]
                    source,version=s["id"],s["version"]
                original=request(root,token,f"/api/source/{source}/original/{version}")
                expected=[HEAD,*ROWS]
                if kind=="pdf":
                    text=PdfReader(io.BytesIO(paths["pdf"])).pages[0].extract_text()
                    expected=[["Page","Text"],["Page 1",text]]
                meta=api(root,token,"document-converter-describe",{"source":source,"version":version})
                section=meta["tables"][0]
                for fmt in TARGETS:
                    body={"source":source,"version":version,"table":section["name"],
                          "header":section["header"],"end":section["end"],"format":fmt}
                    pre=api(root,token,"document-converter-preview",body)
                    check(pre["headers"]==expected[0] and pre["sample"]==expected[1:],
                          f"{kind} preview does not match independent fixture.")
                    raw=request(root,token,"/api/document-converter-download",
                                {**body,"receipt":pre["receipt"],"confirm":True})
                    verify_output(fmt,raw,expected)
                    rows.append({"input":kind,"output":fmt,"status":"passed","bytes":len(raw)})
                check(request(root,token,f"/api/source/{source}/original/{version}")==original,
                      f"{kind} source changed during conversion.")
    return {"status":"passed","cases":len(rows),"data":"synthetic only","results":rows,
            "scope":"PDF visible text verified; other formats independent cell readback; no OCR or layout fidelity"}


if __name__=="__main__":
    print(json.dumps(run(),indent=2))

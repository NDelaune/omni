"""Version-pinned, bounded downloads of explicitly reviewed imported data."""
import csv
import hashlib
import hmac
import io
import json
import re
import secrets
import sqlite3
import unicodedata
import zipfile
from contextlib import closing
from xml.etree import ElementTree as ET

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from pypdf import PdfWriter, PdfReader
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

import store
from extract import extract, MAX_GENERATED_FILE as MAX_FILE
from transform_studio import validate_headers, checked, MAX_COLUMNS, MAX_CELLS, MAX_TEXT

MAX_CONVERTER_ROWS = 10_000

KEY = secrets.token_bytes(32)
MEDIA = {
    "csv": "text/csv", "tsv": "text/tab-separated-values",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json", "xml": "application/xml",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf", "sqlite": "application/vnd.sqlite3",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ET.register_namespace("w", W[1:-1])
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def load(db, who, body):
    sid = body.get("source")
    if type(sid) is not int or not 1 <= sid < 2**63:
        raise ValueError("Choose an imported source.")
    rows = store.visible(db, who, sid)
    if not rows:
        raise PermissionError()
    s = rows[0]
    if body.get("version") != s["head"] or s["warning"]:
        raise ValueError("The source changed or needs attention. Refresh and preview again.")
    return s, json.loads(s["config"]), json.loads(s["tables"])


def describe(db, who, body):
    if set(body) != {"source", "version"}:
        raise ValueError("Choose an imported source and its version.")
    s, cfg, tables = load(db, who, body)
    return {"source": s["id"], "name": s["name"], "version": s["head"],
            "tables": [{"name": t["name"], "rows": len(t["rows"]),
                "header": cfg["header"]+1 if t["name"] == cfg["table"] else 1,
                "end": cfg["end"] if t["name"] == cfg["table"] else len(t["rows"])}
                for t in tables if not t["hidden"]]}


def _delimited(headers, rows, delimiter):
    # No spreadsheet-safe escape is universally lossless. Reject dangerous cells
    # rather than mutate them or promise that quotation neutralizes formulas.
    for row in [headers, *rows]:
        for val in row:
            normalized = unicodedata.normalize("NFKC",val)
            prefix = normalized
            while prefix and (prefix[0].isspace() or unicodedata.category(prefix[0]) in {"Cc", "Cf", "Zs", "Zl", "Zp"}):
                prefix = prefix[1:]
            if normalized.startswith(("\t","\r","\n")) or prefix.startswith(("=","+","-","@")):
                raise ValueError("CSV/TSV may execute formula-like text or misread signed values. Use XLSX literal text, JSON or another compatible format instead.")
    out = io.StringIO(newline="")
    writer = csv.writer(out, delimiter=delimiter, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerows([headers,*rows])
    return out.getvalue().encode("utf-8")


def _xlsx(headers, rows):
    book=Workbook(write_only=True)
    sheet=book.create_sheet("Converted data")
    for row in [headers,*rows]:
        values=[]
        for value in row:
            cell=WriteOnlyCell(sheet,value=value)
            cell.data_type="s"
            cell.number_format="@"
            values.append(cell)
        sheet.append(values)
    out=io.BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


def _xml(headers, rows):
    if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*",h) or h.lower().startswith("xml") for h in headers):
        raise ValueError("This XML format needs unique plain field names starting with a letter or underscore, with no spaces, colons or reserved xml prefix. Use JSON for other header names.")
    if any("\r" in v for row in rows for v in row):
        raise ValueError("XML newline normalization cannot preserve carriage returns. Choose JSON.")
    root=ET.Element("records")
    for row in rows:
        entry=ET.SubElement(root,"record")
        for h,v in zip(headers,row):
            ET.SubElement(entry,h).text=v
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)


def _docx(headers, rows):
    if len(headers)>12 or len(rows)>500:
        raise ValueError("Word table output is limited to 12 columns and 500 rows. Choose Excel for larger tables.")
    if any("\r" in v or "\t" in v for row in [headers,*rows] for v in row):
        raise ValueError("This Word table cannot preserve carriage returns or tabs as literal cells. Choose XLSX or JSON.")
    root=ET.Element(W+"document")
    body=ET.SubElement(root,W+"body")
    table=ET.SubElement(body,W+"tbl")
    props=ET.SubElement(table,W+"tblPr")
    borders=ET.SubElement(props,W+"tblBorders")
    for side in ("top","left","bottom","right","insideH","insideV"):
        ET.SubElement(borders,W+side,{W+"val":"single",W+"sz":"4",W+"color":"999999"})
    grid=ET.SubElement(table,W+"tblGrid")
    for _ in headers:
        ET.SubElement(grid,W+"gridCol",{W+"w":str(9360//len(headers))})
    for row in [headers,*rows]:
        tr=ET.SubElement(table,W+"tr")
        for value in row:
            tc=ET.SubElement(tr,W+"tc")
            for text in value.split("\n"):
                p=ET.SubElement(tc,W+"p")
                run=ET.SubElement(p,W+"r")
                ET.SubElement(run,W+"t",{XML_SPACE:"preserve"}).text=text
    sect=ET.SubElement(body,W+"sectPr")
    ET.SubElement(sect,W+"pgSz",{W+"w":"12240",W+"h":"15840"})
    ET.SubElement(sect,W+"pgMar",{W+"top":"1440",W+"right":"1440",W+"bottom":"1440",W+"left":"1440",W+"header":"720",W+"footer":"720",W+"gutter":"0"})
    content=b"""<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>"""
    rels=b"""<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>"""
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",content)
        z.writestr("_rels/.rels",rels)
        z.writestr("word/document.xml",ET.tostring(root,encoding="utf-8",xml_declaration=True))
    return out.getvalue()


def _pdf(headers, rows):
    # Printable fixed-width table. Embedded LF becomes additional displayed
    # lines in the same row; no content is clipped or silently wrapped.
    if any(not v.isascii() or any(c!="\n" and not 32<=ord(c)<=126 for c in v) for row in [headers,*rows] for v in row):
        raise ValueError("PDF table output supports printable ASCII and LF line breaks only. Choose DOCX, XLSX or JSON for other text.")
    widths=[max(len(part) for row in [headers,*rows] for part in row[i].split("\n")) for i in range(len(headers))]
    width=sum(widths)+3*(len(widths)-1)
    if width>98:
        raise ValueError("The table is too wide for a readable generated PDF without truncating. Choose another format.")
    def line(row):
        return " | ".join(v.ljust(w) for v,w in zip(row,widths)).rstrip()
    def physical(row):
        split=[v.split("\n") for v in row]
        return [line([col[i] if i<len(col) else "" for col in split])
                for i in range(max(map(len,split)))]
    def literal(s):
        return "("+s.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")+")"
    header_lines=physical(headers)
    row_lines=[l for row in rows for l in physical(row)]
    per_page=46-len(header_lines)
    if per_page<1 or len(row_lines)>200*per_page:
        raise ValueError("PDF output would exceed 200 pages. Choose XLSX or DOCX.")
    writer=PdfWriter()
    for i in range(0,len(row_lines),per_page):
        page=writer.add_blank_page(width=612,height=792)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Courier")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        lines=["Omni converted data - page "+str(i//per_page+1),*header_lines,"-"*width,*row_lines[i:i+per_page]]
        stream=DecodedStreamObject()
        stream.set_data(("BT /F1 9 Tf 12 TL 36 756 Td "+literal(lines[0])+" Tj\n"+
            "\n".join("T* "+literal(x)+" Tj" for x in lines[1:])+"\nET").encode("ascii"))
        page[NameObject("/Contents")]=writer._add_object(stream)
    out=io.BytesIO()
    writer.write(out)
    raw=out.getvalue()
    reader=PdfReader(io.BytesIO(raw),strict=True)
    if len(reader.pages)!=(len(row_lines)+per_page-1)//per_page or any(not p.extract_text() for p in reader.pages):
        raise ValueError("The converted PDF did not pass page verification.")
    return raw


def _sqlite(headers, rows):
    if any(h.casefold() in {"rowid","_rowid_","oid"} for h in headers):
        raise ValueError("A SQLite row ID alias conflicts with these column names. Use the database builder to choose safe names.")
    def ident(s):
        return '"'+s.replace('"','""')+'"'
    columns=",".join(ident(h)+" TEXT NOT NULL" for h in headers)
    placeholders=",".join("?" for _ in headers)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE dataset ("+columns+") STRICT")
        db.executemany("INSERT INTO dataset VALUES ("+placeholders+")",rows)
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("SELECT * FROM dataset ORDER BY rowid").fetchall()!=[tuple(r) for r in rows]:
            raise ValueError("The generated SQLite data did not round-trip exactly.")
        return db.serialize()


def generate(fmt, headers, rows):
    if fmt=="csv": raw=_delimited(headers,rows,",")
    elif fmt=="tsv": raw=_delimited(headers,rows,"\t")
    elif fmt=="xlsx": raw=_xlsx(headers,rows)
    elif fmt=="json": raw=json.dumps([dict(zip(headers,r)) for r in rows],ensure_ascii=False,indent=2).encode("utf-8")
    elif fmt=="xml": raw=_xml(headers,rows)
    elif fmt=="docx": raw=_docx(headers,rows)
    elif fmt=="pdf": raw=_pdf(headers,rows)
    elif fmt=="sqlite": raw=_sqlite(headers,rows)
    else: raise ValueError("Choose a compatible output format.")
    if not 0<len(raw)<=MAX_FILE:
        raise ValueError("The generated file exceeds the 5 MiB download limit.")
    # Independently parse machine-readable/document table formats back through
    # Omni's bounded extractor. A mismatch means no download, never silent loss.
    if fmt not in {"pdf","sqlite"}:
        t=extract("converted."+fmt,raw)
        if len(t)!=1 or [r["values"] for r in t[0]["rows"]]!=[headers,*rows] or any(r["formulas"] or r["excluded"] for r in t[0]["rows"]):
            raise ValueError("The output did not preserve all reviewed literal table values.")
    return raw


def prepare(db, who, body, *, download=False):
    fields={"source","version","table","header","end","format"}
    if set(body)!=(fields|{"receipt","confirm"} if download else fields):
        raise ValueError("Choose source, table, header, row range and format.")
    s,cfg,tables=load(db,who,body)
    table=next((t for t in tables if t["name"]==body["table"] and not t["hidden"]),None)
    if table is None:
        raise ValueError("Choose a visible imported table or document section.")
    start,end=body["header"],body["end"]
    if type(start) is not int or type(end) is not int or not 1<=start<end<=len(table["rows"]) or end-start>MAX_CONVERTER_ROWS:
        raise ValueError("Choose a header and 1 to 10,000 following data rows.")
    selected=table["rows"][start-1:end]
    evidence=s["name"].lower().endswith(".pdf") and table["name"]=="Pages"
    paragraphs=s["name"].lower().endswith(".docx") and table["name"]=="Paragraphs"
    if (evidence or paragraphs) and start!=1:
        raise ValueError("Text evidence uses the original generated header row (row 1).")
    headers=validate_headers(selected[0]["values"])
    if not 1<=len(headers)<=MAX_COLUMNS:
        raise ValueError("Use a table of at most 64 columns.")
    rows=[]
    for index,row in enumerate(selected):
        if row["formulas"] or (row["excluded"] and not (evidence and index>0 and row["excluded"]=="Evidence only")):
            raise ValueError("Selected rows contain formulas or excluded content. Resolve the selection before exporting.")
        if len(row["values"])!=len(headers):
            raise ValueError("Ragged rows cannot be converted without changing cell coverage. Correct first in the source.")
        if index:
            if evidence and row["values"]==["[No extractable text]"]:
                raise ValueError("A selected PDF page has no extractable text. OCR/layout recognition is not provided.")
            rows.append(([row["location"]]+row["values"]) if evidence or paragraphs else list(row["values"]))
    if evidence or paragraphs:
        headers=["Page" if evidence else "Paragraph",*headers]
    checked(headers,rows,max_rows=MAX_CONVERTER_ROWS)
    fmt=body["format"]
    if not isinstance(fmt,str) or fmt not in MEDIA:
        raise ValueError("Choose a compatible output format.")
    warnings=["Exports the selected imported data values only, not the original document's styles, formulas, images, formatting, layout or other sheets. Spreadsheet column visibility/merged presentation and document layout are not retained."]
    omitted=len(table["rows"])-len(selected)
    if omitted or len(tables)>1:
        warnings.append(f"Selected rows only: {omitted} other imported rows and {len(tables)-1} other source sections are not exported.")
    if evidence or paragraphs:
        warnings.append("This is extracted text evidence, not reconstructed structured business tables. Source locators are included; scan/OCR and layout fidelity are not supported.")
    if fmt in {"csv","tsv"}:
        warnings.append("Exact UTF-8 text. Spreadsheet apps may still coerce dates and padded codes; import all fields as Text, or use XLSX.")
    if fmt in {"pdf","docx"}:
        warnings.append("Generated presentation table, not original document layout or a promise of machine-readable round-trip from PDF.")
    if fmt=="sqlite":
        warnings.append("One independent dataset table. All columns and blank cells are literal TEXT; no keys, relations or executable SQL are imported.")
    raw=generate(fmt,headers,rows)
    safe_name=f"omni-converted-{s['id']}.{fmt}"
    payload=json.dumps([list(who),s["id"],s["head"],table["name"],start,end,fmt,headers,rows],
                       ensure_ascii=True,separators=(",",":")).encode()
    receipt=hmac.new(KEY,payload,hashlib.sha256).hexdigest()
    return {"headers":headers,"sample":rows[:12],"rows":len(rows),"table":table["name"],
            "source":s["id"],"version":s["head"],"format":fmt,"header":start,"end":end,
            "name":safe_name,"preview_bytes":len(raw),"limit_bytes":MAX_FILE,"warnings":warnings,
            "receipt":receipt},raw


def preview(db,who,body):
    return prepare(db,who,body)[0]


def download(db,who,body):
    if body.get("confirm") is not True:
        raise ValueError("Review the preview and confirm the selected output first.")
    meta,raw=prepare(db,who,body,download=True)
    receipt=body.get("receipt")
    if not isinstance(receipt,str) or not re.fullmatch(r"[a-f0-9]{64}",receipt) or not hmac.compare_digest(receipt,meta["receipt"]):
        raise ValueError("Preview no longer matches, or access changed. Preview again.")
    store.audit(db,who,"download-converted-data",meta["source"])
    return meta["name"], raw, MEDIA[meta["format"]]

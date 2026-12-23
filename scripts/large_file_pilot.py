"""Local bounded CSV / JSON streaming engine for Omni."""
import argparse
import contextlib
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import struct
import tempfile
import time

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell

CAP=100*1024*1024
CHUNK=1024*1024
LINE=64*1024
CELL=8192
MAX_ROWS=250_000
MAX_COLS=64
MAX_CELLS=1_000_000
BATCH=1000
DB_CAP=256*1024*1024
XLSX_CAP=128*1024*1024
JSON_CAP=256*1024*1024


def row_hash(h,row):
    raw=json.dumps(list(row),ensure_ascii=False,separators=(",",":")).encode()
    h.update(struct.pack(">I",len(raw)))
    h.update(raw)


def stage(source,target,limit):
    h=hashlib.sha256();total=0
    with source.open("rb") as src, target.open("xb") as dest:
        a=os.fstat(src.fileno())
        if not stat.S_ISREG(a.st_mode) or not 0<a.st_size<=limit:
            raise ValueError("Input exceeds pilot byte limit or is not a regular file.")
        while True:
            block=src.read(CHUNK)
            if not block:break
            total+=len(block)
            if total>limit:raise ValueError("Input exceeds pilot byte limit.")
            h.update(block);dest.write(block)
        b=os.fstat(src.fileno())
        if (a.st_size,a.st_mtime_ns)!=(b.st_size,b.st_mtime_ns) or total!=a.st_size:
            raise ValueError("Input changed while staging; retry with a fixed source.")
        dest.flush();os.fsync(dest.fileno())
    return total,h.hexdigest()


def cells(path):
    with path.open("rb") as stream:
        n=0
        while True:
            line=stream.readline(LINE+1)
            if not line:break
            n+=1
            if len(line)>LINE:raise ValueError("Physical CSV row exceeds 64 KiB.")
            text=line.decode("utf-8-sig" if n==1 else "utf-8")
            try: row=next(csv.reader([text],strict=True))
            except csv.Error: raise ValueError("Malformed or multiline CSV row.") from None
            if any(not isinstance(v,str) or len(v.encode("utf-8"))>CELL or
                   re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",v)
                   for v in row):
                raise ValueError("Unsupported or oversized CSV cell.")
            if not row:raise ValueError("Blank rows are not supported.")
            yield row


def json_cells(path, *, max_record_bytes=LINE):
    """Incrementally decode flat array records, never read the whole array.

    Numeric lexical values are retained as text; booleans as true/false
    and null as blank. Each record must use the same exact header set.
    """
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError("Duplicate JSON field.")
            result[k]=v
        return result
    def constant(_):
        raise ValueError("Non-finite JSON number.")
    decoder=json.JSONDecoder(object_pairs_hook=pairs,parse_int=str,parse_float=str,parse_constant=constant)
    with path.open("r",encoding="utf-8-sig",newline="") as stream:
        buf="";pos=0;eof=False
        def refill():
            nonlocal buf,pos,eof
            if eof:return
            more=stream.read(65536)
            if not more:eof=True
            buf=buf[pos:]+more
            pos=0
        def skip():
            nonlocal pos
            while True:
                match=re.compile(r"[ \t\r\n]*").match(buf,pos)
                pos=match.end()
                if pos<len(buf):return buf[pos]
                if eof:return None
                refill()
        def advance(expected):
            nonlocal pos
            if skip()!=expected:raise ValueError("Malformed JSON array.")
            pos+=1
        advance("[")
        if skip()=="]":raise ValueError("JSON needs at least one data record.")
        headers=None
        while True:
            if skip()!="{":raise ValueError("JSON input must be a flat array of objects.")
            while True:
                try:
                    obj,end=decoder.raw_decode(buf,pos)
                    break
                except json.JSONDecodeError:
                    if eof or len(buf)-pos>=max_record_bytes:
                        raise ValueError("Malformed or oversized JSON record.") from None
                    refill()
                except RecursionError:
                    raise ValueError("Nested JSON records are unsupported.") from None
            if len(buf[pos:end].encode("utf-8"))>max_record_bytes:
                raise ValueError("JSON record exceeds 64 KiB.")
            pos=end
            if not isinstance(obj,dict) or not obj:raise ValueError("Expected a nonempty flat JSON object.")
            if headers is None:
                headers=list(obj);yield headers
            elif set(obj)!=set(headers):
                raise ValueError("All JSON rows must have the same fields.")
            row=[]
            for key in headers:
                val=obj[key]
                if val is None:val=""
                elif type(val) is bool:val="true" if val else "false"
                elif not isinstance(val,str):raise ValueError("Nested JSON values are unsupported.")
                if len(val.encode("utf-8"))>CELL or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",val):
                    raise ValueError("Unsupported or oversized JSON cell.")
                row.append(val)
            yield row
            delim=skip()
            if delim=="]":
                advance("]")
                if skip() is not None:raise ValueError("Unexpected trailing JSON data.")
                return
            advance(",")
            # Trailing comma is refused on the next iteration.


def write_json(database,destination,headers,expected,rows):
    """Stream one object at a time; independently decode all output records."""
    with contextlib.closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as db,destination.open("xb") as out:
        out.write(b"[\n")
        for index,row in enumerate(db.execute("SELECT * FROM dataset ORDER BY rowid")):
            if index:out.write(b",\n")
            out.write(json.dumps(dict(zip(headers,row)),ensure_ascii=False,separators=(",",":")).encode("utf-8"))
            if out.tell()+3>JSON_CAP:raise ValueError("JSON output exceeds the 256 MiB limit.")
        out.write(b"\n]\n")
    # An independent line-by-line reader of our canonical flat array,
    # not a full file buffer and not the input parser.
    h=hashlib.sha256();row_hash(h,headers);count=0
    with destination.open("rb") as f:
        if f.readline()!=b"[\n":raise RuntimeError("JSON framing mismatch.")
        for line in f:
            if line==b"]\n":break
            payload=line.rstrip(b"\n")
            if payload.endswith(b","):payload=payload[:-1]
            obj=json.loads(payload)
            if list(obj)!=headers:raise RuntimeError("JSON header mismatch.")
            row_hash(h,[obj[k] for k in headers]);count+=1
        if count!=rows or h.hexdigest()!=expected or line!=b"]\n" or f.read(1):
            raise RuntimeError("JSON readback mismatch.")


def file_digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


def run(source,job,*,limit=CAP):
    source=Path(source).resolve(strict=True)
    job=Path(job)
    job=job.parent.resolve(strict=True)/job.name
    if not 1<=limit<=CAP:raise ValueError("Pilot limit out of range.")
    if not source.is_file() or source.suffix.lower() not in {".csv",".json"}:raise ValueError("Select a local CSV or JSON file.")
    if not 0<source.stat().st_size<=limit:raise ValueError("Input exceeds pilot byte limit or is empty.")
    if shutil.disk_usage(job.parent).free < 10*limit+64*1024*1024:
        raise ValueError("Insufficient disk space for a controlled pilot.")
    job.mkdir(mode=0o700,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="staging-",dir=job) as temp:
        temp=Path(temp)
        staged=temp/("source"+source.suffix.lower());database=temp/"converted.sqlite3";xlsx=temp/"converted.xlsx";json_out=temp/"converted.json"
        start=time.perf_counter();size,original=stage(source,staged,limit)
        stage_seconds=time.perf_counter()-start
        reader=json_cells(staged) if staged.suffix=='.json' else cells(staged)
        try:
            headers=next(reader,None)
            if (not headers or len(headers)>MAX_COLS or
                any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}",h) or
                    h.casefold() in {"rowid","oid","_rowid_"} for h in headers)
                or len(set(h.casefold() for h in headers))!=len(headers)):
                raise ValueError("Choose unique simple headers; SQLite row aliases are reserved.")
            digest=hashlib.sha256();row_hash(digest,headers)
            rows=0;batch=[];start=time.perf_counter()
            ident=lambda h:'"'+h+'"'
            with contextlib.closing(sqlite3.connect(database)) as db:
                db.execute("PRAGMA journal_mode=DELETE")
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA cache_size=-8192")
                db.execute("PRAGMA temp_store=FILE")
                db.execute(f"PRAGMA max_page_count={DB_CAP//4096}")
                cols=",".join(ident(h)+" TEXT NOT NULL" for h in headers)
                db.execute("CREATE TABLE dataset("+cols+") STRICT")
                sql="INSERT INTO dataset VALUES("+",".join("?" for _ in headers)+")"
                for row in reader:
                    rows+=1
                    if len(row)!=len(headers) or not any(row) or rows>MAX_ROWS or (rows+1)*len(headers)>MAX_CELLS:
                        raise ValueError("Invalid row shape or pilot row/cell limit exceeded.")
                    row_hash(digest,row);batch.append(row)
                    if len(batch)>=BATCH:
                        with db:db.executemany(sql,batch)
                        batch.clear()
                if batch:
                    with db:db.executemany(sql,batch)
                if not rows:raise ValueError("A data row is required.")
                if db.execute("PRAGMA integrity_check(1)").fetchone()!=("ok",):
                    raise RuntimeError("Database integrity check failed.")
                db.commit()
        finally:
            reader.close()
        db_seconds=time.perf_counter()-start
        expected=digest.hexdigest()
        start=time.perf_counter()
        # Workbook temporary XML resides inside the explicitly selected job.
        old_temp=tempfile.tempdir;tempfile.tempdir=str(temp)
        try:
            wb=Workbook(write_only=True);sheet=wb.create_sheet("Converted data")
            def append(row):
                out=[]
                for v in row:
                    c=WriteOnlyCell(sheet,value=v);c.data_type="s";c.number_format="@";out.append(c)
                sheet.append(out)
            try:
                append(headers); h=hashlib.sha256();row_hash(h,headers);seen=0
                with contextlib.closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as db:
                    cursor=db.execute("SELECT * FROM dataset ORDER BY rowid")
                    while True:
                        group=cursor.fetchmany(BATCH)
                        if not group:break
                        for row in group:row_hash(h,row);append(row);seen+=1
                if h.hexdigest()!=expected or seen!=rows:raise RuntimeError("SQLite readback mismatch.")
                wb.save(xlsx)
            finally:
                wb.close()
        finally:tempfile.tempdir=old_temp
        excel_seconds=time.perf_counter()-start
        if xlsx.stat().st_size>XLSX_CAP:raise ValueError("Pilot workbook output cap exceeded.")
        start=time.perf_counter();h=hashlib.sha256();count=0
        book=load_workbook(xlsx,read_only=True,data_only=False)
        try:
            for cells_row in book.active.iter_rows():
                if any(c.data_type=="f" for c in cells_row):raise RuntimeError("Unexpected formula cell.")
                row=[c.value if c.value is not None else "" for c in cells_row]
                row_hash(h,row);count+=1
        finally:book.close()
        if count!=rows+1 or h.hexdigest()!=expected:raise RuntimeError("Excel readback mismatch.")
        write_json(database,json_out,headers,expected,rows)
        if file_digest(source)!=original:raise ValueError("Original source no longer matches staged bytes.")
        verification_seconds=time.perf_counter()-start
        # Only completed jobs receive RESULT.json; publish without overwriting.
        for p in (database,xlsx,json_out):os.link(p,job/p.name)
        results={"status":"passed","input_bytes":size,"rows":rows,"columns":len(headers),
                 "data_values":rows*len(headers),"chunk_bytes":CHUNK,"batch_rows":BATCH,
                 "source_sha256":original,"row_digest":expected,"sqlite_bytes":database.stat().st_size,
                 "xlsx_bytes":xlsx.stat().st_size,"json_bytes":json_out.stat().st_size,"stage_seconds":round(stage_seconds,3),
                 "sqlite_seconds":round(db_seconds,3),"xlsx_seconds":round(excel_seconds,3),
                 "verification_seconds":round(verification_seconds,3),
                 "source_unchanged":True,"sqlite_and_xlsx_exact":True,"json_exact":True}
        with (job/"RESULT.json").open("x",encoding="utf-8") as f:json.dump(results,f,indent=2)
        return results


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path);parser.add_argument("new_job_directory",type=Path)
    args=parser.parse_args()
    try:print(json.dumps(run(args.source,args.new_job_directory),indent=2))
    except (OSError,ValueError,RuntimeError,sqlite3.Error,UnicodeError) as exc:
        parser.exit(1,"Pilot stopped; no completed result was published. "+str(exc)+"\n")

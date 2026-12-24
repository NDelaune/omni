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
from zipfile import ZipFile, ZIP_DEFLATED

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.writer.excel import ExcelWriter

MIB=1024*1024
GIB=1024*MIB
CAP=500*MIB
CHUNK=1024*1024
LINE=64*1024
CELL=8192
MAX_ROWS=1_100_000
MAX_COLS=64
MAX_CELLS=5_000_000
ROWS_PER_SHEET=1_048_575
BATCH=1000
DB_CAP=2*GIB
XLSX_CAP=GIB
JSON_CAP=2*GIB
XLSX_XML_CAP=5*GIB
MAX_WORKING_SPACE=12*GIB
MIN_FREE_SPACE=64*MIB


def row_hash(h,row):
    raw=json.dumps(list(row),ensure_ascii=False,separators=(",",":")).encode()
    h.update(struct.pack(">I",len(raw)))
    h.update(raw)


def stage(source,target,limit,progress=None):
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
            check_space(target.parent)
            if progress is not None:progress("staging",0)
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


def notify(progress,phase,rows):
    if progress is not None:progress(phase,rows)


def check_space(path):
    if shutil.disk_usage(path).free < MIN_FREE_SPACE:
        raise ValueError("Insufficient protected disk space.")


def write_json(database,destination,headers,expected,rows,progress=None):
    """Stream one object at a time; independently decode all output records."""
    notify(progress,"json",0)
    with contextlib.closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as db,destination.open("xb") as out:
        out.write(b"[\n")
        for index,row in enumerate(db.execute("SELECT * FROM dataset ORDER BY rowid")):
            payload=json.dumps(dict(zip(headers,row)),ensure_ascii=False,separators=(",",":")).encode("utf-8")
            prefix=b",\n" if index else b""
            if out.tell()+len(prefix)+len(payload)+3>JSON_CAP:
                raise ValueError("JSON output exceeds the pilot bound.")
            out.write(prefix);out.write(payload)
            if (index+1)%BATCH==0:
                check_space(destination.parent);notify(progress,"json",index+1)
        out.write(b"\n]\n")
    notify(progress,"json",rows)
    notify(progress,"json_verify",0)
    # An independent line-by-line reader of the canonical flat array,
    # not a full-file buffer and not the input parser.
    h=hashlib.sha256();row_hash(h,headers);count=0;prior_comma=None
    with destination.open("rb") as f:
        if f.readline()!=b"[\n":raise RuntimeError("JSON framing mismatch.")
        while True:
            line=f.readline(LINE*8+MAX_COLS*512)
            if not line or line==b"]\n":break
            if not line.endswith(b"\n") or prior_comma is False:
                raise RuntimeError("JSON framing mismatch.")
            payload=line[:-1];prior_comma=payload.endswith(b",")
            if prior_comma:payload=payload[:-1]
            obj=json.loads(payload)
            if not isinstance(obj,dict) or list(obj)!=headers or any(type(v) is not str for v in obj.values()):
                raise RuntimeError("JSON output schema mismatch.")
            row_hash(h,[obj[k] for k in headers]);count+=1
            if count%BATCH==0:notify(progress,"json_verify",count)
        if count!=rows or h.hexdigest()!=expected or prior_comma is not False or line!=b"]\n" or f.read(1):
            raise RuntimeError("JSON readback mismatch.")
    notify(progress,"json_verify",count)


def file_digest(path,progress=None,phase="source_verify",rows=0):
    with path.open("rb") as f:
        if progress is None:return hashlib.file_digest(f,"sha256").hexdigest()
        h=hashlib.sha256()
        while block:=f.read(CHUNK):
            h.update(block);notify(progress,phase,rows)
        return h.hexdigest()


class BoundedOutput:
    """Seekable ZIP output which cannot grow past the XLSX byte budget."""
    def __init__(self,stream,limit,checkpoint):
        self.stream,self.limit,self.checkpoint=stream,limit,checkpoint
        self.last=0

    def __getattr__(self,name):
        return getattr(self.stream,name)

    def write(self,data):
        if self.stream.tell()+len(data)>self.limit:
            raise ValueError("Pilot workbook output cap exceeded.")
        n=self.stream.write(data)
        if self.stream.tell()-self.last>=CHUNK:
            self.last=self.stream.tell();self.checkpoint()
        return n


def run(source,job,*,limit=CAP,progress=None):
    source=Path(source).resolve(strict=True)
    job=Path(job)
    job=job.parent.resolve(strict=True)/job.name
    if not 1<=limit<=CAP:raise ValueError("Pilot limit out of range.")
    if not source.is_file() or source.suffix.lower() not in {".csv",".json"}:raise ValueError("Select a local CSV or JSON file.")
    input_size=source.stat().st_size
    if not 0<input_size<=limit:raise ValueError("Input exceeds pilot byte limit or is empty.")
    # Reserve conservatively for expanding text and on-disk workbook XML.
    # Also check the free-space floor at bounded checkpoints during writes.
    if shutil.disk_usage(job.parent).free < min(MAX_WORKING_SPACE,64*input_size+MIN_FREE_SPACE):
        raise ValueError("Insufficient disk space for a controlled pilot.")
    job.mkdir(mode=0o700,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="staging-",dir=job) as temp:
        temp=Path(temp)
        staged=temp/("source"+source.suffix.lower());database=temp/"converted.sqlite3";xlsx=temp/"converted.xlsx";json_out=temp/"converted.json"
        notify(progress,"staging",0)
        start=time.perf_counter()
        size,original=stage(source,staged,limit,progress)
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
            notify(progress,"sqlite",0)
            with contextlib.closing(sqlite3.connect(database)) as db:
                db.execute("PRAGMA page_size=4096")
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
                        batch.clear();check_space(temp);notify(progress,"sqlite",rows)
                if batch:
                    with db:db.executemany(sql,batch)
                if not rows:raise ValueError("A data row is required.")
                check_space(temp);notify(progress,"sqlite",rows)
                if db.execute("PRAGMA integrity_check(1)").fetchone()!=("ok",):
                    raise RuntimeError("Database integrity check failed.")
                db.commit()
        finally:
            reader.close()
        db_seconds=time.perf_counter()-start
        expected=digest.hexdigest()
        start=time.perf_counter()
        # Write-only sheets are split at Excel's real limit (header included).
        # Bound escaping/markup estimates as well as the actual ZIP output.
        notify(progress,"xlsx",0)
        old_temp=tempfile.tempdir;tempfile.tempdir=str(temp)
        try:
            wb=Workbook(write_only=True);sheet=None;sheet_count=0;xml_budget=0
            def append(row):
                nonlocal xml_budget
                # 6x covers XML entity escaping; 256 bytes/cell covers cell
                # and style markup, coordinate, inline string and row markup.
                xml_budget+=64+sum(256+6*len(v.encode("utf-8")) for v in row)
                if xml_budget>XLSX_XML_CAP:
                    raise ValueError("Workbook XML working-space budget exceeded.")
                out=[]
                for v in row:
                    c=WriteOnlyCell(sheet,value=v);c.data_type="s";c.number_format="@";out.append(c)
                sheet.append(out)
            def next_sheet():
                nonlocal sheet,sheet_count
                if sheet is not None:sheet.close()
                sheet_count+=1
                sheet=wb.create_sheet("Converted data" if sheet_count==1 else f"Converted data {sheet_count}")
                append(headers)
            try:
                next_sheet();h=hashlib.sha256();row_hash(h,headers);seen=0
                with contextlib.closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as db,contextlib.closing(db.execute("SELECT * FROM dataset ORDER BY rowid")) as cursor:
                    while True:
                        group=cursor.fetchmany(BATCH)
                        if not group:break
                        for row in group:
                            if seen and seen%ROWS_PER_SHEET==0:next_sheet()
                            row_hash(h,row);append(row);seen+=1
                        check_space(temp);notify(progress,"xlsx",seen)
                if h.hexdigest()!=expected or seen!=rows:raise RuntimeError("SQLite readback mismatch.")
                def zip_checkpoint():
                    check_space(temp);notify(progress,"xlsx",seen)
                with xlsx.open("xb") as stream:
                    archive=ZipFile(BoundedOutput(stream,XLSX_CAP,zip_checkpoint),"w",ZIP_DEFLATED,allowZip64=True)
                    try:
                        ExcelWriter(wb,archive).write_data()
                    except BaseException:
                        # A rejected ZIP write must not defer archive cleanup to
                        # __del__ after the Windows file handle has closed.
                        with contextlib.suppress(Exception):archive.close()
                        raise
                    else:archive.close()
            finally:
                # On cancel/malformed input, explicitly close write-only XML
                # generators before Windows tries to remove staging files.
                for ws in wb.worksheets:
                    if not ws.closed:
                        with contextlib.suppress(Exception):ws.close()
                wb.close()
        finally:tempfile.tempdir=old_temp
        excel_seconds=time.perf_counter()-start
        if xlsx.stat().st_size>XLSX_CAP:raise ValueError("Pilot workbook output cap exceeded.")
        start=time.perf_counter();h=hashlib.sha256();row_hash(h,headers);count=0
        notify(progress,"xlsx_verify",0)
        book=load_workbook(xlsx,read_only=True,data_only=False)
        try:
            expected_sheets=(rows+ROWS_PER_SHEET-1)//ROWS_PER_SHEET
            if len(book.worksheets)!=expected_sheets or sheet_count!=expected_sheets:
                raise RuntimeError("Excel sheet count mismatch.")
            for sheet_idx,ws in enumerate(book.worksheets):
                sheet_rows=0;iterator=ws.iter_rows()
                try:
                    for cells_row in iterator:
                        if any(c.data_type=="f" for c in cells_row):raise RuntimeError("Unexpected formula cell.")
                        row=[c.value if c.value is not None else "" for c in cells_row]
                        if sheet_rows==0:
                            if row!=headers:raise RuntimeError("Excel repeated header mismatch.")
                        else:
                            row_hash(h,row);count+=1
                            if count%BATCH==0:notify(progress,"xlsx_verify",count)
                        sheet_rows+=1
                finally:iterator.close()
                expected_sheet_rows=min(ROWS_PER_SHEET,rows-sheet_idx*ROWS_PER_SHEET)
                if sheet_rows!=expected_sheet_rows+1:
                    raise RuntimeError("Excel sheet row count mismatch.")
        finally:book.close()
        if count!=rows or h.hexdigest()!=expected:raise RuntimeError("Excel readback mismatch.")
        notify(progress,"xlsx_verify",count)
        write_json(database,json_out,headers,expected,rows,progress)
        notify(progress,"source_verify",rows)
        if file_digest(source,progress,"source_verify",rows)!=original:raise ValueError("Original source no longer matches staged bytes.")
        verification_seconds=time.perf_counter()-start
        # Only completed jobs receive RESULT.json. A canceled or failed
        # conversion never publishes partial verified outputs.
        results={"status":"passed","input_bytes":size,"rows":rows,"columns":len(headers),
                 "data_values":rows*len(headers),"chunk_bytes":CHUNK,"batch_rows":BATCH,
                 "source_sha256":original,"row_digest":expected,"sqlite_bytes":database.stat().st_size,
                 "xlsx_bytes":xlsx.stat().st_size,"json_bytes":json_out.stat().st_size,"stage_seconds":round(stage_seconds,3),
                 "sqlite_seconds":round(db_seconds,3),"xlsx_seconds":round(excel_seconds,3),
                 "verification_seconds":round(verification_seconds,3),"xlsx_sheets":sheet_count,
                 "source_unchanged":True,"sqlite_and_xlsx_exact":True,"json_exact":True}
        notify(progress,"publishing",rows)
        published=[]
        try:
            for p in (database,xlsx,json_out):
                os.link(p,job/p.name);published.append(job/p.name)
            receipt=job/"RESULT.json"
            with receipt.open("x",encoding="utf-8") as f:
                published.append(receipt);json.dump(results,f,indent=2)
        except BaseException:
            for path in reversed(published):
                with contextlib.suppress(OSError):path.unlink()
            raise
        return results


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path);parser.add_argument("new_job_directory",type=Path)
    args=parser.parse_args()
    try:print(json.dumps(run(args.source,args.new_job_directory),indent=2))
    except (OSError,ValueError,RuntimeError,sqlite3.Error,UnicodeError) as exc:
        parser.exit(1,"Pilot stopped; no completed result was published. "+str(exc)+"\n")

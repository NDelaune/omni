"""Opt-in local CSV chunk sessions and disk-backed conversion jobs."""
from contextlib import closing
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
import uuid
from scripts.large_file_pilot import CAP, DB_CAP, XLSX_CAP, file_digest, run

CHUNK=2*1024*1024
MAX_JOBS=2
OWNER_UPLOAD_QUOTA=600*1024*1024
RESERVE_BYTES=14*1024*1024*1024
def reserve_bytes(size):
    # Size-scaled conservative admission check; worker also checks actual free space.
    return 512*1024*1024 + (RESERVE_BYTES-512*1024*1024)*size//CAP
DISK_FLOOR=64*1024*1024

class Cancelled(Exception):
    pass
SCHEMA="""CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, tenant TEXT NOT NULL, owner TEXT NOT NULL,
 name TEXT NOT NULL, size INTEGER NOT NULL, received INTEGER NOT NULL DEFAULT 0,
 state TEXT NOT NULL, created INTEGER NOT NULL, result TEXT,
 phase TEXT NOT NULL DEFAULT 'uploading', rows_processed INTEGER NOT NULL DEFAULT 0);
 CREATE TABLE IF NOT EXISTS chunks(job TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
 idx INTEGER NOT NULL, size INTEGER NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(job,idx));"""
MIME={"xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","sqlite":"application/vnd.sqlite3","json":"application/json"}


def folder_ok(p,parent):
    if p.is_symlink() or getattr(p,"is_junction",lambda:False)() or p.resolve()!=p or p.parent!=parent:
        raise PermissionError("Unsafe job location.")
    return p


def connect(root):
    db=sqlite3.connect(root/"jobs.sqlite3", timeout=10)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def clean_id(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{32}",value):
        raise ValueError("Choose an existing upload job.")
    return value


def summary(row):
    return {k:row[k] for k in ("id","name","size","received","state","created","phase","rows_processed")} | (
        {"result":json.loads(row["result"])} if row["result"] else {}) | {"can_retry":row["state"] in {"failed","cancelled"}}


class FileDownload:
    def __init__(self,path,name,mime):
        self.file=path.open("rb")
        self.name,self.mime=name,mime
        self.size=os.fstat(self.file.fileno()).st_size
    def blocks(self):
        try:
            while data:=self.file.read(1024*1024):
                yield data
        finally:self.file.close()


class LargeJobs:
    def __init__(self,workspace):
        self.workspace=Path(workspace).resolve()
        parent=self.workspace.parent
        root=parent/("."+self.workspace.name+".large-jobs")
        root.mkdir(mode=0o700,exist_ok=True)
        self.root=folder_ok(root,parent)
        with closing(connect(self.root)) as db,db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            names={r["name"] for r in db.execute("PRAGMA table_info(jobs)")}
            if "phase" not in names:
                db.execute("ALTER TABLE jobs ADD COLUMN phase TEXT NOT NULL DEFAULT 'uploading'")
                db.execute("UPDATE jobs SET phase=state")
            if "rows_processed" not in names:
                db.execute("ALTER TABLE jobs ADD COLUMN rows_processed INTEGER NOT NULL DEFAULT 0")

    def directory(self,job):
        return folder_ok(self.root/clean_id(job),self.root)

    def owned(self,db,who,job):
        row=db.execute("SELECT * FROM jobs WHERE id=? AND tenant=? AND owner=?",
                       (clean_id(job),*who)).fetchone()
        if row is None:raise PermissionError()
        return row

    def list(self,who):
        with closing(connect(self.root)) as db:
            return {"jobs":[summary(r) for r in db.execute(
                "SELECT * FROM jobs WHERE tenant=? AND owner=? ORDER BY created DESC",who)],
                    "cap_bytes":CAP,"chunk_bytes":CHUNK,"owner_upload_quota_bytes":OWNER_UPLOAD_QUOTA,"max_jobs":MAX_JOBS}

    def create(self,who,b):
        if set(b)!={"name","size"}:raise ValueError("Choose a CSV or JSON file and declare its size.")
        name,size=b["name"],b["size"]
        if (not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,119}",name)
                or not name.lower().endswith((".csv",".json")) or type(size) is not int or not 0<size<=CAP):
            raise ValueError(f"Choose a named CSV or JSON file up to {CAP//(1024*1024)} MiB.")
        with closing(connect(self.root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM jobs").fetchone()[0]>=MAX_JOBS:
                raise ValueError("The large-file lab has two retained jobs. Discard an old job first.")
            retained=db.execute("SELECT COALESCE(sum(size),0) FROM jobs WHERE tenant=? AND owner=?",who).fetchone()[0]
            if retained+size>OWNER_UPLOAD_QUOTA:
                raise ValueError("Your retained upload quota is 600 MiB. Discard an inactive job first.")
            self.reserve(db,additional=size)
            job=uuid.uuid4().hex;folder=self.directory(job);folder.mkdir(mode=0o700)
            db.execute("INSERT INTO jobs(id,tenant,owner,name,size,state,created) VALUES(?,?,?,?,?,'uploading',?)",
                       (job,*who,name,size,int(time.time())))
            return summary(self.owned(db,who,job))

    def reserve(self,db,additional=0):
        pending=db.execute("SELECT size FROM jobs WHERE state IN ('uploading','queued','running','cancelling')")
        needed=sum(reserve_bytes(r["size"]) for r in pending)
        if additional:needed+=reserve_bytes(additional)
        if shutil.disk_usage(self.root).free < needed+DISK_FLOOR:
            raise ValueError("Not enough reserved disk space for protected large-file processing.")

    def append(self,who,b):
        if set(b)!={"job","index","data","digest"}:raise ValueError("Invalid chunk fields.")
        idx,encoded,expected=b["index"],b["data"],b["digest"]
        if (type(idx) is not int or not 0<=idx<(CAP+CHUNK-1)//CHUNK
                or not isinstance(encoded,str) or len(encoded)>4*((CHUNK+2)//3)
                or not isinstance(expected,str) or not re.fullmatch(r"[a-f0-9]{64}",expected)):
            raise ValueError("Invalid chunk index, length or digest.")
        data=base64.b64decode(encoded,validate=True)
        if hashlib.sha256(data).hexdigest()!=expected:
            raise ValueError("Chunk checksum failed. Select the same file and retry.")
        with closing(connect(self.root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=self.owned(db,who,b["job"]);max_len=min(CHUNK,row["size"]-idx*CHUNK)
            if row["state"]!="uploading" or max_len<=0 or len(data)!=max_len:
                raise ValueError("Chunk does not match the declared upload size or state.")
            part=self.directory(row["id"])/f"part-{idx:03d}.bin"
            prior=db.execute("SELECT size,digest FROM chunks WHERE job=? AND idx=?",(row["id"],idx)).fetchone()
            if prior:
                if prior["size"]!=len(data) or prior["digest"]!=expected or not part.is_file() or part.is_symlink() or part.stat().st_size!=len(data) or hashlib.sha256(part.read_bytes()).hexdigest()!=expected:
                    raise ValueError("Previously uploaded chunk differs. Discard and restart with the correct file.")
                return summary(row)
            if idx*CHUNK!=row["received"]:
                raise ValueError("Upload chunks in order, starting at the first byte.")
            # A crash between writing the part and recording metadata can leave
            # an orphan part. Accept it only if size and bytes match exactly.
            if part.exists():
                if part.is_symlink() or not part.is_file() or part.stat().st_size!=len(data) or hashlib.sha256(part.read_bytes()).hexdigest()!=expected:
                    raise ValueError("Incomplete chunk needs a fresh job.")
            else:
                if shutil.disk_usage(self.root).free < DISK_FLOOR+len(data):
                    raise ValueError("Not enough protected disk space to accept this chunk.")
                with part.open("xb") as stream:
                    stream.write(data);stream.flush();os.fsync(stream.fileno())
            db.execute("INSERT INTO chunks VALUES(?,?,?,?)",(row["id"],idx,len(data),expected))
            db.execute("UPDATE jobs SET received=received+? WHERE id=?",(len(data),row["id"]))
            return summary(self.owned(db,who,row["id"]))

    def finish(self,who,b):
        if set(b)!={"job","confirm"} or b["confirm"] is not True:
            raise ValueError("Confirm processing the uploaded fictional data.")
        with closing(connect(self.root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=self.owned(db,who,b["job"])
            if row["state"] not in {"uploading","queued"} or row["received"]!=row["size"]:
                raise ValueError("Upload all chunks before starting conversion.")
            if row["state"]=="uploading" and db.execute("SELECT 1 FROM jobs WHERE state IN ('queued','running','cancelling')").fetchone():
                raise ValueError("Another conversion is already processing. Check again later.")
            self.reserve(db)
            db.execute("UPDATE jobs SET state='queued',phase='queued',rows_processed=0,result=NULL WHERE id=?",(row["id"],))
            job=row["id"]
        return self.launch(who,job)

    def launch(self,who,job):
        # Worker claims queued state transactionally. A duplicate click or retry
        # after a server restart cannot run two conversions for the same job.
        env={k:os.environ[k] for k in ("SystemRoot","WINDIR","LANG") if k in os.environ}
        env.update(PYTHONNOUSERSITE="1",TEMP=str(self.root),TMP=str(self.root))
        try:
            subprocess.Popen([sys.executable,str(Path(__file__).resolve()),"--worker",str(self.root),job],
                  cwd=Path(__file__).resolve().parent,env=env,stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except OSError:
            # Leave queued state recoverable by a repeated explicit start.
            raise ValueError("Worker could not start. Retry conversion.")
        with closing(connect(self.root)) as db:return summary(self.owned(db,who,job))

    def cancel(self,who,b):
        if set(b)!={"job","confirm"} or b["confirm"] is not True:
            raise ValueError("Confirm pausing this upload or cancelling its conversion.")
        with closing(connect(self.root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=self.owned(db,who,b["job"])
            if row["state"] in {"uploading","queued"}:state="cancelled"
            elif row["state"]=="running":state="cancelling"
            elif row["state"] in {"cancelling","cancelled"}:return summary(row)
            else:raise ValueError("This job is not active.")
            db.execute("UPDATE jobs SET state=?,phase=?,result=NULL WHERE id=?",(state,state,row["id"]))
            return summary(self.owned(db,who,row["id"]))

    def retry(self,who,b):
        if set(b)!={"job","confirm"} or b["confirm"] is not True:
            raise ValueError("Confirm retrying this retained upload.")
        with closing(connect(self.root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=self.owned(db,who,b["job"])
            if row["state"] not in {"failed","cancelled"}:
                raise ValueError("Only inactive failed or cancelled jobs can be retried.")
            self.reserve(db,additional=row["size"])
            job=row["id"]
            complete=row["received"]==row["size"]
            if complete and db.execute("SELECT 1 FROM jobs WHERE state IN ('queued','running','cancelling')").fetchone():
                raise ValueError("Another conversion is already processing. Check again later.")
            state="queued" if complete else "uploading"
            db.execute("UPDATE jobs SET state=?,phase=?,rows_processed=0,result=NULL WHERE id=?",(state,state,job))
            if not complete:return summary(self.owned(db,who,job))
        return self.launch(who,job)

    def download(self,who,b):
        if set(b)!={"job","format"} or b["format"] not in MIME:raise ValueError("Choose Excel, SQLite or JSON.")
        with closing(connect(self.root)) as db:
            row=self.owned(db,who,b["job"])
            if row["state"]!="complete" or not row["result"]:raise ValueError("Wait for verified completion.")
            fmt=b["format"]; ext={"xlsx":"xlsx","sqlite":"sqlite3","json":"json"}[fmt]; name="converted."+ext
            directory=self.directory(row["id"])
            path=folder_ok(directory/"result",directory)/name
            if not path.is_file() or path.is_symlink():raise ValueError("Verified output unavailable.")
            expected=json.loads(row["result"])[fmt+"_bytes"]
            expected_hash=json.loads(row["result"])[fmt+"_sha256"]
            if path.stat().st_size!=expected or file_digest(path)!=expected_hash:raise ValueError("Verified output integrity changed.")
            return FileDownload(path,"omni-large-"+row["id"][:8]+("."+ext),MIME[fmt])

    def discard(self,who,b):
        if set(b)!={"job","confirm"} or b["confirm"] is not True:raise ValueError("Confirm discarding this temporary job.")
        with closing(connect(self.root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            row=self.owned(db,who,b["job"])
            if row["state"] in {"queued","running","cancelling"}:raise ValueError("Wait for the worker to finish before discarding.")
            folder=self.directory(row["id"])
            if folder.exists():shutil.rmtree(folder)
            db.execute("DELETE FROM jobs WHERE id=?",(row["id"],))
        return {"discarded":True}


def worker(root,job):
    root=Path(root).resolve(strict=True);folder=folder_ok(root/clean_id(job),root)
    with closing(connect(root)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM jobs WHERE id=?",(job,)).fetchone()
        if row is None or row["state"]!="queued":return
        db.execute("UPDATE jobs SET state='running',phase='assembling',rows_processed=0 WHERE id=?",(job,))
    source=folder/("source"+Path(row["name"]).suffix.lower())
    result_dir=folder/"result"
    last_update=0.0;last_phase=None
    def progress(phase,rows=0,force=False):
        nonlocal last_update,last_phase
        now=time.monotonic()
        if not force and phase==last_phase and now-last_update<0.25:return
        with closing(connect(root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            state=db.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()
            if state is None or state["state"]!="running":raise Cancelled()
            if shutil.disk_usage(root).free<DISK_FLOOR:raise ValueError("Insufficient protected disk space.")
            db.execute("UPDATE jobs SET phase=?,rows_processed=? WHERE id=?",(phase,rows,job))
        last_update=now;last_phase=phase
    def clear_attempt():
        if result_dir.exists():
            folder_ok(result_dir,folder)
            shutil.rmtree(result_dir)
        if source.exists():
            if source.is_symlink() or not source.is_file():raise PermissionError("Unsafe source.")
            source.unlink()
    try:
        if shutil.disk_usage(root).free<reserve_bytes(row["size"]):raise ValueError("Insufficient protected disk space.")
        clear_attempt()
        progress("assembling",force=True)
        h=hashlib.sha256();total=0
        with closing(connect(root)) as db,source.open("xb") as target:
            parts=db.execute("SELECT idx,size,digest FROM chunks WHERE job=? ORDER BY idx",(job,)).fetchall()
            for i,part in enumerate(parts):
                progress("assembling")
                path=folder/f"part-{i:03d}.bin"
                if part["idx"]!=i or path.is_symlink() or path.stat().st_size!=part["size"] or part["size"]>CHUNK:
                    raise ValueError("Missing or invalid chunk.")
                data=path.read_bytes()
                if hashlib.sha256(data).hexdigest()!=part["digest"]:raise ValueError("Chunk integrity failed.")
                target.write(data);h.update(data);total+=len(data)
            target.flush();os.fsync(target.fileno())
        if total!=row["size"]:raise ValueError("Incomplete upload.")
        result=run(source,result_dir,progress=progress)
        if result["source_sha256"]!=h.hexdigest() or result["input_bytes"]!=total or not result["sqlite_and_xlsx_exact"] or not result["json_exact"]:
            raise ValueError("Output verification failed.")
        safe={k:result[k] for k in ("rows","columns","data_values","xlsx_bytes","sqlite_bytes","json_bytes","source_unchanged","sqlite_and_xlsx_exact","json_exact","stage_seconds","sqlite_seconds","xlsx_seconds","verification_seconds","source_sha256","row_digest","xlsx_sheets")}
        for fmt,name in (("xlsx","converted.xlsx"),("sqlite","converted.sqlite3"),("json","converted.json")):
            progress("checksums",result["rows"],force=True)
            safe[fmt+"_sha256"]=file_digest(result_dir/name,progress,"checksums",result["rows"])
        with closing(connect(root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            state=db.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()
            if state is None or state["state"]!="running":raise Cancelled()
            db.execute("UPDATE jobs SET state='complete',phase='complete',rows_processed=?,result=? WHERE id=?",(result["rows"],json.dumps(safe),job))
        for part in parts:
            try:(folder/f"part-{part['idx']:03d}.bin").unlink()
            except OSError:pass
    except Exception as exc:
        try:clear_attempt()
        except (OSError,PermissionError):pass
        with closing(connect(root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            state=db.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()
            if state and state["state"] in {"running","cancelling"}:
                terminal="cancelled" if isinstance(exc,Cancelled) or state["state"]=="cancelling" else "failed"
                db.execute("UPDATE jobs SET state=?,phase=?,result=NULL WHERE id=?",(terminal,terminal,job))


if __name__=="__main__":
    if len(sys.argv)!=4 or sys.argv[1]!="--worker":raise SystemExit(2)
    worker(sys.argv[2],sys.argv[3])

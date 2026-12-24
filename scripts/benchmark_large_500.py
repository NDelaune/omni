"""Reproduce Omni's authenticated local streaming benchmark with fictional data only.

Run from the review checkout using the installed Omni Python runtime:
    python scripts/benchmark_large_500.py --scratch-parent <existing-dir> --report <new-json-path>
The default generates two exact 500 MiB files sequentially, each 100,000 rows.
It creates a unique temporary workspace and terminates only its own loopback server.
No benchmark fixture, key or downloaded data is written to the repository.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import socket
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openpyxl import load_workbook
import store

MIB = 1024 ** 2
CHUNK = 2 * MIB
HEADERS = ("sku", "store", "qty", "note")
PREFIX = b"[\n"
SUFFIX = b"]\n"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def row_hash(h, row):
    # Independent implementation of the documented canonical row encoding.
    b = json.dumps(list(row), ensure_ascii=False, separators=(",", ":")).encode()
    h.update(struct.pack(">I", len(b)))
    h.update(b)


def identity(i, note):
    return (f"{i:08d}", f"S{i % 99:03d}", f"{i % 99999:05d}", note)


def encoded_row(kind, row, last):
    if kind == "csv":
        # All large fixture values are safe unquoted ASCII with no delimiter.
        return (",".join(row) + "\n").encode()
    return (
        json.dumps(dict(zip(HEADERS, row)), ensure_ascii=False, separators=(",", ":"))
        + ("\n" if last else ",\n")
    ).encode()


def make_fixture(path, kind, size, rows):
    """Generate exact byte size with deterministic per-row pseudorandom text.

    Padding is distributed evenly; the note cell remains inside 8 KiB.
    ASCII URL-safe base64 avoids quoting/escaping changing the byte arithmetic.
    """
    head = (",".join(HEADERS) + "\n").encode() if kind == "csv" else PREFIX
    tail = b"" if kind == "csv" else SUFFIX
    first = len(encoded_row(kind, identity(0, ""), False))
    last = len(encoded_row(kind, identity(rows - 1, ""), True))
    base = len(head) + len(tail) + first * (rows - 1) + last
    per, extra = divmod(size - base, rows)
    if not 1 <= per <= 8191:
        raise ValueError("Choose more or fewer rows; note sizes must be within 8 KiB.")
    # Incompressible-ish deterministic text, rather than a single repeated letter.
    rng = random.Random(0x4F4D4E49)
    h = hashlib.sha256()
    row_hash(h, HEADERS)
    source = hashlib.sha256()
    with path.open("xb") as f:
        def write(data):
            source.update(data)
            f.write(data)
        write(head)
        for i in range(rows):
            n = per + (i < extra)
            note = base64.urlsafe_b64encode(rng.randbytes((n * 3 + 3) // 4)).decode()[:n]
            row = identity(i, note)
            row_hash(h, row)
            write(encoded_row(kind, row, i == rows - 1))
        write(tail)
    assert path.stat().st_size == size
    return h.hexdigest(), source.hexdigest()


def json_records(path):
    """Read the independently validated canonical flat array, one record per line."""
    with path.open("rb") as f:
        if f.readline() != PREFIX:
            raise AssertionError("Bad JSON array opener")
        line = f.readline(65537)
        if not line or line == SUFFIX:
            raise AssertionError("Missing JSON data")
        while True:
            if len(line) > 65536:
                raise AssertionError("Oversized JSON record")
            following = f.readline(65537)
            last = following == SUFFIX
            marker = b"\n" if last else b",\n"
            assert line.endswith(marker)
            obj = json.loads(line[:-len(marker)])
            assert list(obj) == list(HEADERS)
            yield tuple(obj[key] for key in HEADERS)
            if last:
                assert not f.read(1)
                return
            assert following
            line = following


def csv_records(path):
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f, strict=True)
        assert tuple(next(reader)) == HEADERS
        yield from reader


def sqlite_records(path):
    with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        cursor = db.execute("SELECT * FROM dataset ORDER BY rowid")
        assert tuple(x[0] for x in cursor.description) == HEADERS
        assert db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",)
        yield from cursor


def xlsx_records(path):
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        for sheet in book.worksheets:
            records = sheet.iter_rows()
            assert tuple(c.value for c in next(records)) == HEADERS
            for cells in records:
                assert not any(c.data_type == "f" for c in cells)
                yield tuple(c.value if c.value is not None else "" for c in cells)
    finally:
        book.close()


def verify(path, kind, rows_expected, expected_hash):
    start = time.perf_counter()
    reader = {"csv": csv_records, "json": json_records, "sqlite": sqlite_records, "xlsx": xlsx_records}[kind]
    h = hashlib.sha256()
    row_hash(h, HEADERS)
    count = 0
    for i, row in enumerate(reader(path)):
        assert len(row) == len(HEADERS)
        assert tuple(row[:3]) == identity(i, "")[:3]
        assert all(isinstance(x, str) for x in row)
        row_hash(h, row)
        count += 1
    assert count == rows_expected
    assert h.hexdigest() == expected_hash
    return round(time.perf_counter() - start, 3)


class WinProcessSampler:
    """Sample current working sets of this process and owned server descendants.

    A peak populated by Windows' historical per-process peak is additionally
    tracked for workers observed during a sample; no process command line or
    sensitive content is read. None on non-Windows systems.
    """
    def __init__(self):
        self.available = os.name == "nt"
        if not self.available:
            return
        import ctypes as c
        from ctypes import wintypes as w
        self.c, self.w = c, w
        class Entry(c.Structure):
            _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("pid", w.DWORD),
                        ("heap", c.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                        ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
                        ("exe", w.WCHAR * 260)]
        class Memory(c.Structure):
            _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD)] + [
                (n, c.c_size_t) for n in ("peak", "working", "quota_peak_paged", "quota_paged",
                                         "quota_peak_nonpaged", "quota_nonpaged", "pagefile", "peak_pagefile")]
        self.Entry, self.Memory = Entry, Memory
        self.k = c.WinDLL("kernel32", use_last_error=True)
        self.p = c.WinDLL("psapi", use_last_error=True)
        self.k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
        self.k.CreateToolhelp32Snapshot.restype = w.HANDLE
        self.k.Process32FirstW.argtypes = [w.HANDLE, c.POINTER(Entry)]
        self.k.Process32NextW.argtypes = [w.HANDLE, c.POINTER(Entry)]
        self.k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        self.k.OpenProcess.restype = w.HANDLE
        self.k.CloseHandle.argtypes = [w.HANDLE]
        self.p.GetProcessMemoryInfo.argtypes = [w.HANDLE, c.POINTER(Memory), w.DWORD]

    def sample(self, server_pid):
        if not self.available:
            return None
        c = self.c
        snap = self.k.CreateToolhelp32Snapshot(2, 0)
        if snap == c.c_void_p(-1).value:
            return None
        try:
            entry = self.Entry()
            entry.dwSize = c.sizeof(entry)
            parents = {}
            ok = self.k.Process32FirstW(snap, c.byref(entry))
            while ok:
                parents[entry.pid] = entry.parent
                ok = self.k.Process32NextW(snap, c.byref(entry))
        finally:
            self.k.CloseHandle(snap)
        owned = {server_pid} if server_pid else set()
        while True:
            found = {pid for pid, parent in parents.items() if parent in owned} | owned
            if found == owned:
                break
            owned = found
        def memory(pid):
            handle = self.k.OpenProcess(0x0400 | 0x0010, False, pid)
            if not handle:
                return None
            try:
                m = self.Memory()
                m.cb = c.sizeof(m)
                if self.p.GetProcessMemoryInfo(handle, c.byref(m), c.sizeof(m)):
                    return m.working, m.peak
                return None
            finally:
                self.k.CloseHandle(handle)
        service = memory(server_pid) if server_pid else None
        workers = [m for pid in owned - {server_pid} if pid and (m := memory(pid))]
        own = memory(os.getpid())
        return service, workers, own


class Monitor:
    def __init__(self, folder):
        self.folder = folder
        self.server_pid = None
        self.finished = threading.Event()
        self.sampler = WinProcessSampler()
        self.disk = 0
        self.service_peak = 0
        self.worker_peak = 0
        self.client_peak = 0
        self.max_combined = 0
        self.observed_worker = False
        self.observed_server = False
        self.observed_client = False
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        while not self.finished.is_set():
            try:
                m = self.sampler.sample(self.server_pid or 0)
                if m:
                    service, workers, own = m
                    if service:
                        self.observed_server = True
                        self.service_peak = max(self.service_peak, service[1])
                    if workers:
                        self.observed_worker = True
                        self.worker_peak = max(self.worker_peak, *(x[1] for x in workers))
                    if own:
                        self.observed_client = True
                        self.client_peak = max(self.client_peak, own[1])
                    combined = (service[0] if service else 0) + sum(x[0] for x in workers)
                    self.max_combined = max(self.max_combined, combined)
                total = 0
                for path in self.folder.rglob("*"):
                    try:
                        s = path.stat()
                        if stat.S_ISREG(s.st_mode):
                            total += s.st_size
                    except FileNotFoundError:
                        pass
                self.disk = max(self.disk, total)
            except OSError:
                pass
            self.finished.wait(0.5)

    def close(self):
        self.finished.set()
        self.thread.join()
        return {
            "sampled_scratch_peak_logical_bytes": self.disk,
            "launcher_peak_working_set_mib": round(self.service_peak / MIB, 2) if self.observed_server else None,
            "max_observed_descendant_process_peak_mib": round(self.worker_peak / MIB, 2) if self.observed_worker else None,
            "client_peak_working_set_mib": round(self.client_peak / MIB, 2) if self.observed_client else None,
            "sampled_combined_server_worker_mib": round(self.max_combined / MIB, 2) if self.observed_server else None,
            "sampling_interval_seconds": 0.5,
        }


class Server:
    def __init__(self, scratch, monitor):
        self.scratch, self.monitor = scratch, monitor
        self.db = scratch / "workspace.sqlite3"
        store.initialize(self.db)
        with contextlib.closing(store.connect(self.db)) as db, db:
            self.owner = store.issue(db, "fictional-store", "benchmark")
            self.peer = store.issue(db, "fictional-store", "different-user")
            self.outsider = store.issue(db, "fictional-other", "other-user")
        self.process = None
        self.rate_retries = 0
        self.rate_wait = 0.0
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def start(self):
        assert self.process is None
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.origin = f"http://127.0.0.1:{port}"
        with (self.scratch / "server.log").open("ab") as log:
            self.process = subprocess.Popen(
                [sys.executable, str(ROOT / "app.py"), "--db", str(self.db),
                 "--port", str(port), "--serve-only", "--large-file-pilot"],
                cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.monitor.server_pid = self.process.pid
        for _ in range(100):
            if self.process.poll() is not None:
                raise RuntimeError("Isolated server exited; see its temporary log.")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("Isolated server failed to bind loopback.")

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait(timeout=15)
            # Windows can release inherited file handles just after process exit.
            if os.name == 'nt':
                time.sleep(1.0)
            self.process = None
            self.monitor.server_pid = None

    def request(self, path, body=None, *, key=None, expected=200, destination=None):
        payload = None if body is None else json.dumps(body, separators=(",", ":")).encode()
        headers = {"Authorization": "Bearer " + (self.owner if key is None else key)}
        if payload is not None:
            headers.update({"Content-Type": "application/json", "Origin": self.origin})
        req = urllib.request.Request(self.origin + "/api/large-files" + path, data=payload, headers=headers)
        for _ in range(180):
            try:
                resp = self.opener.open(req, timeout=300)
            except urllib.error.HTTPError as exc:
                resp = exc
            with resp:
                if resp.code == 429 and expected != 429:
                    delay = max(1, min(60, int(resp.headers.get("Retry-After", "1"))))
                    self.rate_retries += 1
                    self.rate_wait += delay
                    time.sleep(delay)
                    continue
                assert resp.code == expected, (path, resp.code, expected, resp.read(500))
                if destination is not None:
                    with destination.open("xb") as f:
                        shutil.copyfileobj(resp, f, length=MIB)
                    return
                return json.load(resp)
        raise RuntimeError("HTTP rate quota did not recover; benchmark stopped.")

    def poll(self, job):
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline:
            state = next(x for x in self.request("")["jobs"] if x["id"] == job)
            if state["state"] in ("complete", "failed", "cancelled"):
                return state
            time.sleep(1)
        raise TimeoutError("Conversion did not reach terminal state within 20 minutes.")


def chunk(job, idx, raw):
    return {"job": job, "index": idx, "data": base64.b64encode(raw).decode("ascii"),
            "digest": hashlib.sha256(raw).hexdigest()}


def upload(server, path, restart_after):
    job = server.request("-create", {"name": path.name, "size": path.stat().st_size})["id"]
    start = time.perf_counter()
    restart_done = False
    with path.open("rb") as f:
        i = 0
        while raw := f.read(CHUNK):
            b = chunk(job, i, raw)
            if i == 0:
                server.request("-append", {**b, "digest": "0" * 64}, expected=400)
                server.request("-append", b, key=server.peer, expected=403)
                server.request("-append", b, key=server.outsider, expected=403)
                server.request("-finish", {"job": job, "confirm": True}, expected=400)
            state = server.request("-append", b)
            assert state["received"] == f.tell()
            i += 1
            if i == restart_after:
                server.stop()
                server.start()
                state = next(x for x in server.request("")["jobs"] if x["id"] == job)
                assert state["received"] == f.tell()
                # Retry the exact final acknowledged chunk and affirm idempotence.
                again = server.request("-append", b)
                assert again["received"] == state["received"]
                server.request("-append", chunk(job, i - 1, b"!" * len(raw)), expected=400)
                restart_done = True
            if i % 50 == 0:
                print(f"{path.suffix} uploaded {i} chunks", flush=True)
    assert restart_done
    return job, round(time.perf_counter() - start, 3), i


def malformed_cases(server):
    for name, raw in [("invalid.csv", b"sku,qty\n00042\n"),
                      ("invalid.json", b'[{"sku":"00042","sku":"00043"}]')]:
        job = server.request("-create", {"name": name, "size": len(raw)})["id"]
        server.request("-append", chunk(job, 0, raw))
        server.request("-finish", {"job": job, "confirm": True})
        state = server.poll(job)
        assert state["state"] == "failed", state
        for fmt in ("xlsx", "sqlite", "json"):
            server.request("-download", {"job": job, "format": fmt}, expected=400)
        server.request("-discard", {"job": job, "confirm": True})


def run_format(server, kind, size, rows, scratch, restart_after):
    source = scratch / ("fictional." + kind)
    start = time.perf_counter()
    expected_hash, source_hash = make_fixture(source, kind, size, rows)
    gen_time = round(time.perf_counter() - start, 3)
    input_read_time = verify(source, kind, rows, expected_hash)
    assert digest(source) == source_hash
    backoffs_before, wait_before = server.rate_retries, server.rate_wait
    job, upload_seconds, chunks = upload(server, source, restart_after)
    start = time.perf_counter()
    server.request("-finish", {"job": job, "confirm": True})
    state = server.poll(job)
    conversion_seconds = round(time.perf_counter() - start, 3)
    assert state["state"] == "complete", state
    result = state["result"]
    assert (result["rows"], result["columns"], result["data_values"]) == (rows, len(HEADERS), rows * len(HEADERS))
    assert result["source_sha256"] == source_hash
    assert result["row_digest"] == expected_hash
    assert result["sqlite_and_xlsx_exact"] and result["json_exact"] and result["source_unchanged"]
    for user in (server.peer, server.outsider):
        assert server.request("", key=user)["jobs"] == []
        for action, body in (("-finish", {"job": job, "confirm": True}),
                             ("-download", {"job": job, "format": "sqlite"}),
                             ("-discard", {"job": job, "confirm": True})):
            server.request(action, body, key=user, expected=403)
    downloaded = {}
    for fmt in ("xlsx", "sqlite", "json"):
        path = scratch / f"downloaded.{fmt}"
        start = time.perf_counter()
        server.request("-download", {"job": job, "format": fmt}, destination=path)
        elapsed = round(time.perf_counter() - start, 3)
        assert path.stat().st_size == result[fmt + "_bytes"]
        assert digest(path) == result[fmt + "_sha256"]
        verification_seconds = verify(path, fmt, rows, expected_hash)
        downloaded[fmt] = {"bytes": path.stat().st_size,
                           "sha256": result[fmt + "_sha256"],
                           "http_download_seconds": elapsed,
                           "independent_readback_seconds": verification_seconds,
                           "matched_values": rows * len(HEADERS)}
        path.unlink()
        print(f"{kind} -> {fmt} passed independent complete readback", flush=True)
    assert digest(source) == source_hash
    source.unlink()
    server.request("-discard", {"job": job, "confirm": True})
    assert server.request("")["jobs"] == []
    return {"input_bytes": size, "rows": rows, "columns": len(HEADERS), "data_values": rows * len(HEADERS),
            "source_sha256": source_hash, "row_digest": expected_hash,
            "fixture_seconds": gen_time, "independent_input_read_seconds": input_read_time,
            "chunk_bytes": CHUNK, "chunks": chunks, "restart_after_chunks": restart_after,
            "resume_and_idempotent_replay": True,
            "upload_seconds_including_restart_and_backoff": upload_seconds,
            "background_conversion_seconds": conversion_seconds,
            "status": "passed", "worker_receipt": result, "downloads": downloaded,
            "rate_limit_retries": server.rate_retries - backoffs_before,
            "rate_limit_wait_seconds": round(server.rate_wait - wait_before, 3),
            "original_unchanged": True, "bad_chunk_denied": True,
            "same_tenant_peer_and_other_tenant_denied": True,
            "temporary_job_discarded": True}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scratch-parent", type=Path, required=True, help="Existing local directory, outside repository.")
    p.add_argument("--report", type=Path, required=True, help="New JSON report path outside repository.")
    p.add_argument("--mib", type=int, default=500)
    p.add_argument("--rows", type=int, default=100000)
    p.add_argument("--restart-after", type=int, default=123)
    p.add_argument("--format", choices=("csv", "json", "both"), default="both")
    args = p.parse_args()
    parent = args.scratch_parent.resolve(strict=True)
    report = args.report.resolve()
    if not parent.is_dir() or parent == ROOT or ROOT in parent.parents or report == ROOT or ROOT in report.parents:
        p.error("Scratch directory and report must be outside the repository.")
    if report.exists() or not report.parent.is_dir():
        p.error("Report must be a new file in an existing directory.")
    if args.rows < 1 or not 1 <= args.mib <= 500 or not 1 <= args.restart_after < (args.mib + 1) // 2:
        p.error("Choose a valid size, row count and restart chunk strictly before the last chunk.")
    if shutil.disk_usage(parent).free < 16 * 1024 * MIB:
        p.error("Allow at least 16 GiB free scratch disk for the complete benchmark.")
    with tempfile.TemporaryDirectory(prefix="omni-fictional-500-", dir=parent) as temp:
        scratch = Path(temp)
        monitor = Monitor(scratch)
        server = None
        try:
            server = Server(scratch, monitor)
            server.start()
            listing = server.request("")
            cap = listing["cap_bytes"]
            assert cap == 500 * MIB and listing["chunk_bytes"] == CHUNK
            server.request("-create", {"name": "too-big.csv", "size": cap + 1}, expected=400)
            malformed_cases(server)
            results = {}
            for kind in (("csv", "json") if args.format == "both" else (args.format,)):
                # Disjoint server process per format; same fictional account/workspace.
                server.stop()
                server.start()
                results[kind] = run_format(server, kind, args.mib * MIB, args.rows, scratch, args.restart_after)
        finally:
            if server:
                server.stop()
            measurement = monitor.close()
        result = {"status": "passed", "local_authenticated_http": True,
                  "malformed_csv_and_duplicate_json_refused": True,
                  "cap_plus_one_refused": True, "reported_cap_bytes": cap,
                  "formats": results, "observed_resources": measurement,
                  "notes": ["Single Windows synthetic local benchmark, not a production/load guarantee.",
                            "Input JSON is flat and contains strings; original types outside this fixture normalize to text.",
                            "HTTP path, not full-size browser upload.",
                            "Sampled disk bytes count logical file sizes, not physical allocation (hard links may be counted twice).",
                            "The Windows venv launcher may spawn the real server as its child; descendant peaks are not worker-only. The combined sample covers the launcher and its descendants."]}
    assert not scratch.exists(), "Scratch data cleanup failed."
    result["scratch_removed"] = True
    with report.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print("Benchmark passed; report: " + str(report), flush=True)


if __name__ == "__main__":
    main()

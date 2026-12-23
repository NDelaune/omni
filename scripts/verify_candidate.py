"""Exercise a clean, local Omni instance using only generated and bundled synthetic data."""
import argparse
import base64
import contextlib
import http.client
import io
import json
import platform
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
FILE_LIMIT = 10 * 1024 * 1024


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def available_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def start_args(database, port):
    return [sys.executable, str(ROOT / "app.py"), "--db", str(database), "--port", str(port)]


@contextlib.contextmanager
def local_server(database, port):
    root = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile(mode="w+b") as log:
        proc = subprocess.Popen(start_args(database, port) + ["--serve-only"],
                                cwd=ROOT, stdout=log, stderr=log)
        try:
            until = time.monotonic() + 15
            while time.monotonic() < until:
                if proc.poll() is not None:
                    raise RuntimeError("Omni exited during local startup.")
                try:
                    with urlopen(root + "/", timeout=1) as resp:
                        if b"Omni" in resp.read():
                            break
                except (URLError, TimeoutError, ConnectionError):
                    time.sleep(.1)
            else:
                raise RuntimeError("Omni did not become ready on loopback.")
            yield root
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)


def request(root, token, route, body=None, expected=200):
    flags = {} if body is None else {"data": json.dumps(body).encode("utf-8")}
    req = Request(root + route, headers={"Authorization": "Bearer " + token,
                                         "Content-Type": "application/json"}, **flags)
    try:
        with urlopen(req, timeout=45) as resp:
            check(resp.status == expected, f"{route} did not return the expected status.")
            return resp.read()
    except HTTPError as exc:
        with exc:
            if exc.code != expected:
                raise RuntimeError(f"{route} returned HTTP {exc.code}, expected {expected}.") from None
            return exc.read()


def api(root, token, route, body=None, expected=200):
    return json.loads(request(root, token, "/api/" + route, body, expected))


def workbook_bytes(rows):
    book = Workbook(write_only=True)
    tab = book.create_sheet("Orders")
    tab.append(["supplier", "po", "line", "sku", "quantity", "unit"])
    for i in range(1, rows + 1):
        tab.append(["Synthetic test supplier", "SYNTH-LOAD", str(i), f"{i:06}", 10, "each"])
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def encoded(value):
    return base64.b64encode(value).decode("ascii")


def key(database, port):
    ran = subprocess.run(start_args(database, port) + ["--issue-key", "Synthetic only", "release verifier"],
                         cwd=ROOT, capture_output=True, text=True, timeout=20, check=True)
    token = ran.stdout.strip()
    check(bool(token) and len(token.split()) == 1, "Could not issue a temporary test key.")
    return token


def cancelled_upload(port, token, body):
    """Model a client cancelling a normal upload before it has sent the whole file."""
    raw = json.dumps(body).encode("utf-8")
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=10)) as conn:
        conn.putrequest("POST", "/api/import")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(len(raw)))
        conn.putheader("Authorization", "Bearer " + token)
        conn.endheaders()
        conn.send(raw[:len(raw) // 2])
        # Normal client disconnect without the rest of the request.


def sample_drill(database):
    port = available_port()
    token = key(database, port)
    with local_server(database, port) as root:
        check(b"Receipt coverage" in request(root, token, "/app.js"), "Browser assets not served.")
        started = time.monotonic()
        api(root, token, "sample", {})
        sample_seconds = round(time.monotonic() - started, 3)
        initial = api(root, token, "workspace")
        issue = next((i for i in initial["report"]["issues"] if i.get("alias")), None)
        check(issue is not None, "Bundled synthetic alias was not found.")
        after = api(root, token, "alias-confirm", issue)
        first = next((line for line in after["lines"] if line["po"] == "PO-1048" and line["line"] == "10"), {})
        check(first.get("outstanding") == "24" and len(first.get("evidence", [])) == 4,
              "Bundled shortage or evidence was incorrect.")
        check(any(l["outstanding"] is None for l in after["lines"]),
              "The bundled unknown-balance fixture was not present.")
        book = load_workbook(io.BytesIO(request(root, token, "/api/workbook")), read_only=True)
        try:
            check({"Purchase orders", "Warehouse evidence"}.issubset(book.sheetnames),
                  "Excel report did not contain the expected evidence sheets.")
        finally:
            book.close()
    with local_server(database, port) as root:
        check(api(root, token, "export")["lines"] == after["lines"],
              "Synthetic results changed after restart.")
    return sample_seconds


def import_drill(database, rows):
    port = available_port()
    token = key(database, port)
    workbook = workbook_bytes(rows)
    upload = {"name": "synthetic-pilot-size.xlsx", "data": encoded(workbook)}
    cols = ("supplier", "po", "line", "sku", "quantity", "unit")
    with local_server(database, port) as root:
        started = time.monotonic()
        preview = api(root, token, "preview", upload)
        check(preview["tables"][0]["count"] == rows + 1, "Synthetic workbook preview lost rows.")
        cfg = {"role": "orders", "table": preview["tables"][0]["name"], "header": 0,
               "end": rows + 1, "columns": {k: i for i, k in enumerate(cols)}}
        version = api(root, token, "import", {**upload, "base": None, "config": cfg})["version"]
        elapsed = round(time.monotonic() - started, 3)
        original = api(root, token, "workspace")
        check(len(original["report"]["lines"]) == rows, "Published workbook lost order lines.")
        source = original["sources"][0]

        def verify_unchanged():
            current = api(root, token, "workspace")
            check(len(current["sources"]) == 1 and current["sources"][0]["version"] == version,
                  "A failed replacement changed the active source version.")
            check(len(current["report"]["lines"]) == rows, "A failed replacement lost order lines.")
            data = request(root, token, f"/api/source/{source['id']}/original")
            check(data == workbook, "A failed replacement changed the original workbook bytes.")

        replacement = {**upload, "base": version, "config": {**cfg, "end": rows + 2},
                       "data": encoded(workbook_bytes(rows + 1))}
        cancelled_upload(port, token, replacement)
        verify_unchanged()
        too_large = {**replacement, "data": encoded(b"A" * (FILE_LIMIT + 1))}
        api(root, token, "import", too_large, expected=400)
        verify_unchanged()
    with local_server(database, port) as root:
        verify_unchanged()
        new_version = api(root, token, "import", replacement)["version"]
        check(new_version != version, "A complete retry did not publish a new source version.")
        current = api(root, token, "workspace")
        check(current["sources"][0]["version"] == new_version and
              len(current["report"]["lines"]) == rows + 1,
              "The complete retry did not recover the expected source and rows.")
    return {"rows": rows, "bytes": len(workbook), "preview_and_import_seconds": elapsed}


def run(rows):
    with tempfile.TemporaryDirectory(prefix="omni-candidate-check-") as t:
        root = Path(t)
        seconds = sample_drill(root / "sample.sqlite3")
        workbook = import_drill(root / "load.sqlite3", rows)
    return {
        "status": "passed",
        "data": "synthetic only",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "checks": {
            "local_server_and_assets": "passed",
            "sample_import_seconds": seconds,
            "sample_24_unit_shortage_and_unknown_line": "passed",
            "xlsx_evidence_export": "passed",
            "pilot_size_workbook": workbook,
            "cancelled_upload_keeps_active_version": "passed",
            "oversize_replacement_keeps_active_version": "passed",
            "restart_and_reopen": "passed",
            "complete_retry_publishes_new_version": "passed",
        },
        "not_assessed": ["keyboard/browser usability", "process interruption during database commit",
                         "macOS/Windows unless run on that OS", "buyer sign-off",
                         "hosted deployment"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=3000, help="Synthetic XLSX data rows (1–5000).")
    args = parser.parse_args()
    if not 1 <= args.rows <= 5000:
        parser.error("--rows must be from 1 to 5000")
    try:
        result = run(args.rows)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Candidate verification failed: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

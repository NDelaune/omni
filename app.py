"""Omni local and shared WSGI application."""

import argparse
import base64
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path
from urllib.parse import quote, urlsplit

from waitress import create_server

import batch_import
import database_export
import document_converter
import data_relationships


import inventory
import inventory_correction
import inventory_discrepancy
import inventory_mappings
import inventory_identity
import inventory_movement
import inventory_forecast
import stock_review
import transform_studio
import security_controls
import large_file_jobs
import stock_balance
import store
from analysis_tools import export_book, pivot
from engine import FIELDS, REQUIRED, validate_scope
from extract import MAX_FILE

ROOT = Path(__file__).resolve().parent
SAMPLES = {
    "supplier-orders.csv": "orders",
    "warehouse-receiving.xlsx": "receipts",
    "sales-export.csv": "sales",
}
SLOTS = threading.BoundedSemaphore(2)



def analysis_name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80:
        raise ValueError("Enter an analysis name of 1 to 80 characters.")
    if not value.strip().isprintable():
        raise ValueError("An analysis name cannot contain control characters.")
    return value.strip()


def analysis_source(db, who, sid):
    if type(sid) is not int or not 1 <= sid < 2**63:
        raise ValueError("Select a source.")
    allowed = store.visible(db, who, sid)
    if not allowed:
        raise PermissionError()
    source = allowed[0]
    cfg = json.loads(source["config"])
    table = next(t for t in json.loads(source["tables"]) if t["name"] == cfg["table"])
    return source, cfg, table


def analysis_layout(cfg, table):
    header = table["rows"][cfg["header"]]["values"]
    return store.digest(json.dumps([table["name"], cfg["header"], header]).encode())


def analysis_settings(body, cfg, table):
    keys = ("group", "column", "measure")
    settings = {key: body[key] for key in keys}
    width = len(table["rows"][cfg["header"]]["values"])
    if any(i is not None and (type(i) is not int or not 0 <= i < width)
           for i in settings.values()):
        raise ValueError("Select an available grouping or measure column.")
    query = body.get("query", "")
    if not isinstance(query, str) or len(query) > 200:
        raise ValueError("Analysis filters are limited to 200 characters.")
    return {**settings, "query": query}


def parse(name, data, isolated=False):
    if not 0 < len(data) <= MAX_FILE:
        raise ValueError("Select a file between 1 byte and 10 MiB.")
    if not SLOTS.acquire(timeout=2):
        raise ValueError("Import workers are busy. Retry in a moment.")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                k: os.environ[k]
                for k in ("SystemRoot", "WINDIR", "LANG")
                if k in os.environ
            }
            try:
                command = [sys.executable, "-I", str(ROOT / "extract.py"), name]
                if isolated:
                    command = [
                        "docker",
                        "run",
                        "--rm",
                        "--pull=never",
                        "--network=none",
                        "--read-only",
                        "--cap-drop=ALL",
                        "--security-opt=no-new-privileges",
                        "--memory=512m",
                        "--memory-swap=512m",
                        "--pids-limit=16",
                        "--cpus=1",
                        "-i",
                        "omni-parser:1",
                        name,
                    ]
                proc = subprocess.run(
                    command,
                    check=False,
                    input=data,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    timeout=25,
                    cwd=tmp,
                    env=None if isolated else env,
                )
            except FileNotFoundError:
                raise ValueError(
                    "Isolated parser unavailable. Install the Omni parser image on the server."
                ) from None
            except subprocess.TimeoutExpired:
                raise ValueError("Import exceeded the processing time limit.") from None
        if proc.returncode or not proc.stdout:
            try:
                msg = json.loads(proc.stdout)["error"]
            except (ValueError, KeyError, TypeError):
                msg = "The file-processing worker could not read this file."
            raise ValueError(msg)
        return json.loads(proc.stdout)
    finally:
        SLOTS.release()


def defaults(table, role):
    headers = [s.strip().lower() for s in table["rows"][0]["values"]]
    return {
        "role": role,
        "table": table["name"],
        "header": 0,
        "end": len(table["rows"]),
        "columns": {f: headers.index(f) for f in FIELDS if f in headers},
        "coverage": "",
    }


def safe_name(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[^/\\:\x00-\x1f\x7f]{1,150}", value
    ):
        raise ValueError("Invalid filename.")
    return value


class Application:
    def __init__(self, path, origin, shared=False, large_file_pilot=False):
        self.path, self.origin, self.shared = path, origin, shared
        store.initialize(path)
        self.security_events = security_controls.SecurityEvents(path)
        self.quotas = security_controls.RequestQuotas()
        self.large_jobs = large_file_jobs.LargeJobs(path) if large_file_pilot and not shared else None

    def __call__(self, e, start):
        status = "200 OK"
        headers = security_controls.headers(self.shared)
        event = "boundary-rejected"
        mime = "application/json"
        try:
            if not security_controls.trusted_boundary(e, self.origin):
                raise PermissionError()
            path, method = e["PATH_INFO"], e["REQUEST_METHOD"]
            if method == "GET" and path in ("/", "/app.js", "/style.css"):
                file = ROOT / "static" / ({"/": "index.html"}.get(path, path[1:]))
                mime = {
                    ".html": "text/html; charset=utf-8",
                    ".js": "text/javascript",
                    ".css": "text/css",
                }[file.suffix]
                payload = file.read_bytes()
            else:
                self.quotas.before_auth(e)
                with contextlib.closing(store.connect(self.path)) as db, db:
                    event = "authentication-rejected"
                    token = security_controls.bearer(e.get("HTTP_AUTHORIZATION", ""))
                    user = store.authenticate(db, token, require_expiry=self.shared)
                    if not user:
                        raise PermissionError()
                    who = tuple(user)
                    self.quotas.authenticated(who, path)
                    event = "authorization-denied"
                    if method == "POST":
                        body = security_controls.read_json(e)
                    else:
                        body = {}
                    result = self.route(db, who, method, path, body, token)
                    if isinstance(result, large_file_jobs.FileDownload):
                        # Open only after the current key/owner checks. Stream
                        # bounded chunks; never read the whole output on the server.
                        headers.extend([("Content-Disposition","attachment; filename*=UTF-8''"+quote(result.name,safe="")),
                            ("Content-Type",result.mime),("Content-Length",str(result.size))])
                        try:start("200 OK",headers)
                        except Exception:
                            result.file.close()
                            raise
                        return result.blocks()
                    if isinstance(result, tuple):
                        name, payload, mime = result
                        headers.append(
                            (
                                "Content-Disposition",
                                "attachment; filename*=UTF-8''" + quote(name, safe=""),
                            )
                        )
                    else:
                        payload = json.dumps(
                            result, default=str, allow_nan=False
                        ).encode()
        except PermissionError:
            self.security_events.record(event)
            status, payload = (
                "403 Forbidden",
                b'{"error":"Access denied. Open your workspace with a valid access key."}',
            )
        except security_controls.RateLimited as exc:
            self.security_events.record("rate-limited")
            status = exc.status
            headers.append(("Retry-After", str(exc.retry_after)))
            payload = json.dumps({"error": str(exc)}).encode()
        except security_controls.RequestRejected as exc:
            self.security_events.record("input-rejected")
            status = exc.status
            payload = json.dumps({"error": str(exc)}).encode()
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            msg = (
                str(exc) if type(exc) is ValueError else "Invalid request or selection."
            )
            status, payload = (
                "400 Bad Request",
                json.dumps({"error": msg[:220]}).encode(),
            )
        except LookupError:
            status, payload = "404 Not Found", b'{"error":"Resource unavailable."}'
        except Exception:  # noqa: BLE001 - suppress sensitive server details at the HTTP boundary
            self.security_events.record("internal-error")
            status, payload = (
                "500 Internal Server Error",
                b'{"error":"Workspace operation failed. Check local storage and retry."}',
            )
        start(
            status,
            headers + [("Content-Type", mime), ("Content-Length", str(len(payload)))],
        )
        return [payload]

    def check_session(self, db, who, token):
        current = store.authenticate(db, token, require_expiry=self.shared)
        if current is None or tuple(current) != who:
            raise PermissionError()

    def route(self, db, who, method, path, b, token):
        if path.startswith("/api/large-files"):
            if self.large_jobs is None or self.shared:
                raise PermissionError()
            db.execute("BEGIN IMMEDIATE" if method=="POST" else "BEGIN")
            self.check_session(db, who, token)
            if path=="/api/large-files" and method=="GET":
                return self.large_jobs.list(who)
            routes={"/api/large-files-create":self.large_jobs.create,
                    "/api/large-files-append":self.large_jobs.append,
                    "/api/large-files-finish":self.large_jobs.finish,
                    "/api/large-files-download":self.large_jobs.download,
                    "/api/large-files-cancel":self.large_jobs.cancel,
                    "/api/large-files-retry":self.large_jobs.retry,
                    "/api/large-files-discard":self.large_jobs.discard}
            if method=="POST" and path in routes:
                return routes[path](who,b)
            raise LookupError()
        if path in ("/api/preview", "/api/import") and method == "POST":
            name = safe_name(b["name"])
            previous = store.head(db, who, name)
            base = previous["head"] if previous else None
            try:
                data = base64.b64decode(b["data"], validate=True)
                tables = parse(name, data, self.shared)
            except ValueError:
                if previous:
                    db.execute("BEGIN IMMEDIATE")
                    self.check_session(db, who, token)
                    db.execute(
                        "UPDATE sources SET warning=? WHERE id=? AND head=?",
                        ("Latest read failed at " + store.now(), previous["id"], base),
                    )
                    db.commit()
                raise
            if path.endswith("preview"):
                db.execute("BEGIN")
                self.check_session(db, who, token)
                return {
                    "base": base,
                    "catalog": store.catalog_entries(db, who).get(previous["id"]) if previous else None,
                    "tables": [
                        {**t, "count": len(t["rows"]), "rows": t["rows"][:50]}
                        for t in tables
                    ],
                    "fields": FIELDS,
                    "required": REQUIRED,
                }
            cfg = b["config"]
            if (
                not isinstance(cfg, dict)
                or set(cfg)
                - {
                    "role",
                    "table",
                    "columns",
                    "header",
                    "end",
                    "coverage",
                    "receipt_scope",
                    "modified",
                    "complete",
                }
                or len(json.dumps(cfg)) > 8192
            ):
                raise ValueError("Invalid source configuration.")
            if (
                not isinstance(cfg.get("coverage", ""), str)
                or len(cfg.get("coverage", "")) > 500
            ):
                raise ValueError("Coverage note is limited to 500 characters.")
            metadata = store.validate_catalog(b["catalog"]) if "catalog" in b else None
            db.execute("BEGIN IMMEDIATE")
            self.check_session(db, who, token)
            version = store.publish(db, who, name, data, tables, cfg, b["base"])
            if metadata is not None:
                store.set_catalog_entry(db, who, store.head(db, who, name)["id"], metadata)
            return {"version": version}
        if method == "POST" and path == "/api/batch-import":
            return batch_import.publish_one(
                db, who, b, parse_file=lambda name, data: parse(name, data, self.shared),
                default_config=defaults, normalize_name=safe_name,
                authorize=lambda: self.check_session(db, who, token),
            )
        db.execute("BEGIN IMMEDIATE" if method == "POST" else "BEGIN")
        self.check_session(db, who, token)
        if method == "POST" and path == "/api/sql-export-describe":
            return database_export.describe(db, who, b)
        if method == "POST" and path == "/api/sql-export-preview":
            return database_export.preview(db, who, b)
        if method == "POST" and path == "/api/sql-export-download":
            return database_export.download(db, who, b)
        if method == "GET" and path == "/api/inventory-stores":
            return {"stores": inventory.stores(db, who)}
        if method == "POST" and path == "/api/inventory-store":
            if self.shared:
                raise PermissionError()
            return inventory.create_store(db, who, b["name"])
        if method == "POST" and path == "/api/inventory-source":
            described = inventory.describe(db, who, b["source"])
            sid = b.get("store")
            saved = None
            layout = "new"
            if sid is not None:
                inventory.store_access(db, who, sid, write=True)
                saved = inventory_mappings.suggest(db, who, sid, described["columns"])
                if saved is not None:
                    layout = "matched"
                elif inventory_mappings.has_template(db, who, sid):
                    layout = "changed"
            if saved is not None:
                described["suggested"] = saved
            elif layout == "changed":
                # Do not silently replace a previously approved mapping with
                # guesses based on similar-looking headings.
                described["suggested"] = dict.fromkeys(inventory.ALIASES)
            return {**described, "saved_mapping": saved is not None, "layout": layout}
        if method == "POST" and path == "/api/inventory-access-list":
            return {"members": inventory.list_store_access(db, who, b["store"])}
        if method == "POST" and path == "/api/inventory-access":
            inventory.set_store_access(db, who, b["store"], b["user"], b["role"])
            return {"ok": True}
        if method == "POST" and path == "/api/stock-balance":
            return stock_balance.plan(db, inventory.stores(db, who), b)
        if method == "POST" and path == "/api/stock-review":
            return stock_review.review(db, inventory.stores(db, who), b)
        if method == "POST" and path == "/api/product-identities":
            return inventory_identity.list_identities(db, who, b)
        if method == "POST" and path == "/api/product-identity-approve":
            result = inventory_identity.approve(db, who, b, store.now())
            if not result["duplicate"]:
                store.audit(db, who, "approve-product-identity")
            return result
        if method == "POST" and path == "/api/product-identity-revoke":
            result = inventory_identity.revoke(db, who, b, store.now())
            if not result["duplicate"]:
                store.audit(db, who, "revoke-product-identity")
            return result
        if method == "POST" and path == "/api/inventory-preview":
            return inventory.preview(db, who, b)
        if method == "POST" and path == "/api/inventory-save":
            remember = b.get("remember_mapping", False)
            if type(remember) is not bool:
                raise ValueError("Choose whether to remember the columns.")
            result = inventory.save(db, who, b, store.now())
            if remember:
                inventory.store_access(db, who, b["store"], write=True)
                described = inventory.describe(db, who, b["source"])
                inventory_mappings.save(db, who, b["store"], described["columns"], b["columns"])
            if not result["duplicate"]:
                store.audit(db, who, "save-inventory-count", b["source"])
                if result.get("quality_reviewed"):
                    store.audit(db, who, "acknowledge-inventory-quality-warning", b["source"])
            return {**result, "mapping_saved": remember}
        if method == "POST" and path == "/api/inventory-list":
            return inventory.get_inventory(db, who, b)
        if method == "POST" and path == "/api/inventory-item-history":
            return inventory.item_history(db, who, b)
        if method == "POST" and path == "/api/inventory-corrections":
            return inventory_correction.history(db, who, b)
        if method == "POST" and path == "/api/inventory-correction-preview":
            return inventory_correction.preview(db, who, b)
        if method == "POST" and path == "/api/inventory-correction-save":
            return inventory_correction.save(db, who, b, store.now())
        if method == "POST" and path == "/api/inventory-movement-preview":
            return inventory_movement.preview(db, who, b)
        if method == "POST" and path == "/api/inventory-movement-save":
            result = inventory_movement.save(db, who, b, store.now())
            if result["saved"]:
                store.audit(db, who, "approve-inventory-movements", b["source"])
            return result
        if method == "POST" and path == "/api/inventory-movement-list":
            return inventory_movement.listing(db, who, b)
        if method == "POST" and path == "/api/inventory-movement-reconcile":
            return inventory_movement.reconcile(db, who, b)
        if method == "POST" and path == "/api/inventory-forecast":
            return inventory_forecast.forecast(db, who, b)
        if method == "POST" and path == "/api/inventory-discrepancy":
            return inventory_discrepancy.reconcile(db, who, b)
        if method == "POST" and path == "/api/document-converter-describe":
            return document_converter.describe(db, who, b)
        if method == "POST" and path == "/api/document-converter-preview":
            return document_converter.preview(db, who, b)
        if method == "POST" and path == "/api/document-converter-download":
            return document_converter.download(db, who, b)
        if method == "POST" and path == "/api/transform-describe":
            return transform_studio.describe(db, who, b)
        if method == "POST" and path == "/api/transform-preview":
            return transform_studio.preview(db, who, b)
        if method == "POST" and path == "/api/transform-save":
            return transform_studio.save(db, who, b)
        if method == "POST" and path == "/api/catalog-entry":
            return store.set_catalog_entry(db, who, b["id"], b["catalog"])
        if method == "GET" and (m := re.fullmatch(r"/api/catalog-history/([0-9]{1,19})", path)):
            sid = int(m[1])
            if not 1 <= sid < 2**63:
                raise LookupError()
            return {"versions": store.source_versions(db, who, sid)}
        if method == "GET" and path == "/api/workspace":
            ss = store.sources(db, who)
            invitations = [
                dict(r)
                for r in db.execute(
                    "SELECT s.id,s.name,s.owner FROM grants g JOIN sources s ON s.id=g.source WHERE s.tenant=? AND g.user=? AND g.accepted=0",
                    who,
                )
            ]
            return {
                "user": who[1],
                "tenant": who[0],
                "shared": self.shared,
                "large_file_pilot": self.large_jobs is not None,
                "invitations": invitations,
                "sources": [{k: v for k, v in s.items() if k != "tables"} for s in ss],
                "report": store.current_report(db, who, ss),
                "analyses": store.analysis_definitions(db, who),
                "views": [
                    dict(r)
                    for r in db.execute(
                        "SELECT name,criteria FROM views WHERE tenant=? AND user=?", who
                    )
                ],
            }
        if method == "POST" and path == "/api/sample":
            if store.sources(db, who):
                raise ValueError("Open an empty workspace to load the example.")
            for name, role in SAMPLES.items():
                data = (ROOT / "examples" / name).read_bytes()
                tables = parse(name, data, self.shared)
                cfg = defaults(tables[0], role)
                cfg["coverage"] = "Synthetic December close · East warehouse"
                cfg["complete"] = True
                store.publish(db, who, name, data, tables, cfg, None)
            return {"ok": True}
        if method == "POST" and path in ("/api/alias-preview", "/api/alias-confirm"):
            return store.resolve(db, who, b, path.endswith("confirm"))
        if method == "POST" and path == "/api/close-scope":
            scope = validate_scope(b)
            db.execute(
                "INSERT OR REPLACE INTO close_scopes VALUES(?,?,?)",
                (*who, json.dumps(scope)),
            )
            store.audit(db, who, "set-close-scope")
            return {"ok": True}
        if method == "POST" and path == "/api/view":
            name, criteria = b["name"], b["criteria"]
            if (
                not isinstance(name, str)
                or not isinstance(criteria, str)
                or not 0 < len(name) <= 80
                or len(criteria) > 200
            ):
                raise ValueError("Enter a view name and a short search.")
            db.execute(
                "INSERT OR REPLACE INTO views VALUES(?,?,?,?)", (*who, name, criteria)
            )
            return {"ok": True}
        if method == "POST" and path == "/api/snapshot":
            result = store.current_report(db, who)
            encoded = json.dumps(result, default=str)
            if len(encoded) > 2 * 1024 * 1024 or not result["sources"]:
                raise ValueError(
                    "Snapshots require at least one source and a report under 2 MiB."
                )
            sid = db.execute(
                "INSERT INTO snapshots(tenant,user,saved,report) VALUES(?,?,?,?)",
                (*who, store.now(), encoded),
            ).lastrowid
            db.executemany(
                "INSERT INTO snapshot_inputs VALUES(?,?)",
                [(sid, s["id"]) for s in result["sources"]],
            )
            db.execute(
                "DELETE FROM snapshots WHERE tenant=? AND user=? AND id NOT IN (SELECT id FROM snapshots WHERE tenant=? AND user=? ORDER BY id DESC LIMIT 5)",
                (*who, *who),
            )
            store.audit(db, who, "save-report")
            return {"ok": True}
        if method == "GET" and path == "/api/history":
            visible = {r["id"] for r in store.visible(db, who)}
            history = []
            for item in db.execute(
                "SELECT * FROM snapshots WHERE tenant=? AND user=? ORDER BY id DESC",
                who,
            ):
                ids = {
                    r[0]
                    for r in db.execute(
                        "SELECT source FROM snapshot_inputs WHERE snapshot=?",
                        (item["id"],),
                    )
                }
                if ids and ids <= visible:
                    result = json.loads(item["report"])
                    history.append(
                        {
                            "saved": item["saved"],
                            "receipt_coverage": result.get("receipt_coverage"),
                            "version": result["version"],
                            "lines": [
                                {
                                    k: l[k]
                                    for k in (
                                        "supplier",
                                        "po",
                                        "line",
                                        "sku",
                                        "outstanding",
                                    )
                                }
                                for l in result["lines"]
                            ],
                        }
                    )
            return history
        if method == "POST" and path == "/api/search":
            query = str(b["query"]).strip().casefold()
            if not 1 <= len(query) <= 200:
                raise ValueError("Enter 1–200 characters.")
            hits = []
            for source in store.sources(db, who):
                for t in source["tables"]:
                    for row in t["rows"]:
                        if query in " ".join(row["values"]).casefold():
                            hits.append(
                                {
                                    "id": source["id"],
                                    "source": source["name"],
                                    "table": t["name"],
                                    "location": row["location"],
                                    "excerpt": " | ".join(row["values"])[:500],
                                }
                            )
                            if len(hits) == 100:
                                return {"hits": hits, "capped": True}
            return {"hits": hits, "capped": False}
        if method == "POST" and path == "/api/relationship-columns":
            return data_relationships.columns(db, who, b)
        if method == "POST" and path == "/api/relationship-preview":
            return data_relationships.preview(db, who, b)
        if method == "POST" and path == "/api/analysis-save":
            name = analysis_name(b["name"])
            source, cfg, table = analysis_source(db, who, b["id"])
            if source["head"] != b["version"]:
                raise ValueError("The source changed. Reopen it before saving an analysis.")
            settings = analysis_settings(b, cfg, table)
            store.save_analysis_definition(
                db, who, name, source["id"], analysis_layout(cfg, table), settings
            )
            return {"name": name}
        if method == "POST" and path == "/api/analysis-run":
            name = analysis_name(b["name"])
            definition = store.get_analysis_definition(db, who, name)
            source, cfg, table = analysis_source(db, who, definition["source"])
            if source["warning"]:
                raise ValueError("The source refresh failed. Verify or refresh it before rerunning.")
            if analysis_layout(cfg, table) != definition["layout"]:
                raise ValueError("The source layout changed. Review its columns and save a new analysis.")
            settings = analysis_settings(json.loads(definition["settings"]), cfg, table)
            return {
                "name": name,
                "source": source["name"],
                "version": source["head"],
                "table": table["name"],
                "settings": settings,
                "labels": {
                    k: table["rows"][cfg["header"]]["values"][settings[k]]
                    if settings[k] is not None else None
                    for k in ("group", "column", "measure")
                },
                "rows": pivot(table, cfg, **settings),
            }
        if method == "POST" and path == "/api/analysis-delete":
            store.delete_analysis_definition(db, who, analysis_name(b["name"]))
            return {"ok": True}
        if method == "POST" and path == "/api/pivot":
            allowed = store.visible(db, who, b["id"])
            if not allowed:
                raise PermissionError()
            source = allowed[0]
            cfg = json.loads(source["config"])
            table = next(
                t for t in json.loads(source["tables"]) if t["name"] == cfg["table"]
            )
            return pivot(
                table,
                cfg,
                b["group"],
                b["column"],
                b["measure"],
                str(b.get("query", ""))[:200],
            )
        if method == "GET" and path in ("/api/export", "/api/workbook"):
            audit = store.current_report(db, who)
            store.audit(db, who, "export")
            if path.endswith("workbook"):
                return (
                    "omni-reconciliation.xlsx",
                    export_book(audit),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            return (
                "omni-reconciliation.json",
                json.dumps(audit, indent=2, default=str).encode(),
                "application/json",
            )
        if method == "POST" and path == "/api/accept":
            count = db.execute(
                "UPDATE grants SET accepted=1 WHERE source=? AND user=? AND source IN (SELECT id FROM sources WHERE tenant=?)",
                (b["id"], who[1], who[0]),
            ).rowcount
            if not count:
                raise PermissionError()
            store.audit(db, who, "accept-source", b["id"])
            return {"ok": True}
        if method == "POST" and path in ("/api/grant", "/api/revoke", "/api/delete"):
            sid = b["id"]
            if not db.execute(
                "SELECT 1 FROM sources WHERE id=? AND tenant=? AND owner=?", (sid, *who)
            ).fetchone():
                raise PermissionError()
            if path.endswith("delete"):
                if db.execute("SELECT 1 FROM inventory_batches b JOIN inventory_voids v ON v.batch_id=b.id WHERE b.source_id=?", (sid,)).fetchone():
                    raise ValueError("This file preserves evidence for a reversed count and cannot be deleted.")
                for rule in db.execute(
                    "SELECT rowid,proof FROM rules WHERE tenant=?", (who[0],)
                ).fetchall():
                    if any(p["id"] == sid for p in json.loads(rule["proof"])):
                        db.execute("DELETE FROM rules WHERE rowid=?", (rule["rowid"],))
                db.execute("DELETE FROM sources WHERE id=?", (sid,))
            else:
                user = b["user"]
                if not db.execute(
                    "SELECT 1 FROM accounts WHERE tenant=? AND user=?", (who[0], user)
                ).fetchone():
                    raise ValueError("Unknown workspace user.")
                if path.endswith("grant"):
                    db.execute(
                        "INSERT OR IGNORE INTO grants(source,user) VALUES(?,?)",
                        (sid, user),
                    )
                else:
                    db.execute(
                        "DELETE FROM grants WHERE source=? AND user=?", (sid, user)
                    )
            store.audit(db, who, path[5:], sid)
            return {"ok": True}
        if method == "GET" and (
            m := re.fullmatch(
                r"/api/source/(\d+)(/original)?(?:/([a-f0-9]{64}))?", path
            )
        ):
            sid = int(m[1])
            allowed = store.visible(db, who, sid)
            s = allowed[0] if allowed else None
            if not s:
                raise PermissionError()
            if m[2]:
                store.audit(db, who, "download-original", sid)
                rev = db.execute(
                    "SELECT original FROM revisions WHERE source=? AND version=?",
                    (sid, m[3] or s["head"]),
                ).fetchone()
                if not rev:
                    raise LookupError()
                return s["name"], rev[0], "application/octet-stream"
            return {"name": s["name"], "tables": json.loads(s["tables"])}
        raise LookupError()


def main():
    p = argparse.ArgumentParser(description="Omni reconciliation workspace")
    p.add_argument(
        "--db", type=Path, default=Path.home() / ".omni" / "workspace.sqlite3"
    )
    p.add_argument("--port", type=int, default=8743)
    p.add_argument(
        "--shared-origin", help="Public HTTPS origin behind a TLS reverse proxy"
    )
    keys = p.add_mutually_exclusive_group()
    keys.add_argument("--issue-key", nargs=2, metavar=("COMPANY", "USER"))
    keys.add_argument("--revoke-key", nargs=2, metavar=("COMPANY", "USER"))
    keys.add_argument("--key-status", action="store_true", help="Show aggregate key expiry/revocation status, without keys or identities.")
    keys.add_argument("--security-status", action="store_true", help="Show local sampled security detections without secrets.")
    keys.add_argument("--create-store", nargs=3, metavar=("COMPANY", "OWNER", "STORE"),
                      help="Provision a store for an existing account from the server console.")
    p.add_argument("--key-ttl-days", type=int, help="New key lifetime (1–365 days; shared default 30).")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--large-file-pilot",action="store_true",help="Enable the local synthetic-data CSV / JSON streaming lab (not shared hosting).")
    p.add_argument(
        "--serve-only",
        action="store_true",
        help="Keep existing keys and start without a browser",
    )
    args = p.parse_args()
    if args.key_ttl_days is not None and (
        not args.issue_key or not 1 <= args.key_ttl_days <= 365
    ):
        p.error("--key-ttl-days requires --issue-key and a value from 1 to 365")
    os.umask(0o077)
    args.db.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    origin = args.shared_origin or f"http://127.0.0.1:{args.port}"
    if args.shared_origin and not security_controls.shared_origin_valid(origin):
        p.error("Use a public HTTPS origin without a path.")
    if args.large_file_pilot and args.shared_origin:
        p.error("The large-file pilot is local-only.")
    app = Application(args.db, origin, bool(args.shared_origin), args.large_file_pilot)
    if args.key_status:
        with contextlib.closing(store.connect(args.db)) as db:
            print(json.dumps(store.key_status(db), indent=2))
        return
    if args.security_status:
        with contextlib.closing(store.connect(args.db)) as db:
            print(json.dumps(security_controls.status(db), indent=2))
        return
    if args.issue_key:
        ttl = args.key_ttl_days if args.key_ttl_days is not None else (30 if args.shared_origin else None)
        with contextlib.closing(store.connect(args.db)) as db, db:
            print(store.issue(db, *args.issue_key, ttl_days=ttl))
        return
    if args.revoke_key:
        with contextlib.closing(store.connect(args.db)) as db, db:
            if not store.revoke_key(db, *args.revoke_key):
                p.error("No matching account.")
        print("Access key revoked. Workspace records were retained.")
        return
    if args.create_store:
        company, owner, name = args.create_store
        with contextlib.closing(store.connect(args.db)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM accounts WHERE tenant=? AND user=?", (company, owner)).fetchone():
                p.error("Provision the owner account first.")
            try:
                inventory.create_store(db, (company, owner), name)
            except ValueError as exc:
                p.error(str(exc))
        print("Store ready. Its owner can assign access from Inventory.")
        return
    server = create_server(
        app,
        host="127.0.0.1",
        port=args.port,
        max_request_body_size=security_controls.MAX_BODY,
        threads=6,
    )
    if not args.shared_origin and not args.serve_only:
        with contextlib.closing(store.connect(args.db)) as db, db:
            token = store.issue(db, "Local workspace", "Local owner")
        url = origin + "/#" + token
        if args.no_browser:
            print(url, flush=True)
        else:
            threading.Timer(0.8, webbrowser.open, args=(url,)).start()
    print(f"Omni running at {origin}. Press Ctrl+C to stop.", flush=True)
    server.run()


if __name__ == "__main__":
    main()

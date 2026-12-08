import hashlib
import json
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from engine import report, validate


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(path):
    with closing(connect(path)) as db, db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS accounts(tenant TEXT,user TEXT,token TEXT UNIQUE,PRIMARY KEY(tenant,user));
        CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT,owner TEXT,name TEXT,head TEXT,warning TEXT DEFAULT '',UNIQUE(tenant,owner,name));
        CREATE TABLE IF NOT EXISTS revisions(source INTEGER REFERENCES sources ON DELETE CASCADE,version TEXT,refreshed TEXT,config TEXT,tables TEXT,original BLOB,PRIMARY KEY(source,version));
        CREATE TABLE IF NOT EXISTS grants(source INTEGER REFERENCES sources ON DELETE CASCADE,user TEXT,accepted INTEGER DEFAULT 0,PRIMARY KEY(source,user));
        CREATE TABLE IF NOT EXISTS rules(tenant TEXT,user TEXT,supplier TEXT,alias TEXT,sku TEXT,proof TEXT,confirmed TEXT,PRIMARY KEY(tenant,user,supplier,alias));
        CREATE TABLE IF NOT EXISTS views(tenant TEXT,user TEXT,name TEXT,criteria TEXT,PRIMARY KEY(tenant,user,name));
        CREATE TABLE IF NOT EXISTS close_scopes(tenant TEXT,user TEXT,scope TEXT,PRIMARY KEY(tenant,user));
        CREATE TABLE IF NOT EXISTS audit(tenant TEXT,user TEXT,action TEXT,source INTEGER,at TEXT);
        CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT,user TEXT,saved TEXT,report TEXT);
        CREATE TABLE IF NOT EXISTS snapshot_inputs(snapshot INTEGER REFERENCES snapshots ON DELETE CASCADE,source INTEGER REFERENCES sources ON DELETE CASCADE,PRIMARY KEY(snapshot,source));
        CREATE TRIGGER IF NOT EXISTS forget_snapshots BEFORE DELETE ON sources BEGIN DELETE FROM snapshots WHERE id IN (SELECT snapshot FROM snapshot_inputs WHERE source=OLD.id); END;
        """)


def issue(db, tenant, user):
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO accounts VALUES(?,?,?) ON CONFLICT(tenant,user) DO UPDATE SET token=excluded.token",
        (tenant, user, digest(token.encode())),
    )
    return token


def digest(b):
    return hashlib.sha256(b).hexdigest()


def visible(db, who, source_id=None):
    return db.execute(
        """SELECT s.*,r.refreshed,r.config,r.tables FROM sources s JOIN revisions r ON r.source=s.id AND r.version=s.head
        WHERE s.tenant=? AND (s.owner=? OR EXISTS(SELECT 1 FROM grants g WHERE g.source=s.id AND g.user=? AND g.accepted=1)) AND (? IS NULL OR s.id=?) ORDER BY s.id""",
        (*who, who[1], source_id, source_id),
    ).fetchall()


def sources(db, who):
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "owner": r["owner"],
            "version": r["head"],
            "refreshed": r["refreshed"],
            "warning": r["warning"],
            "config": json.loads(r["config"]),
            "tables": json.loads(r["tables"]),
        }
        for r in visible(db, who)
    ]


def audit(db, who, action, source=None):
    db.execute("INSERT INTO audit VALUES(?,?,?,?,?)", (*who, action, source, now()))


def head(db, who, name):
    return db.execute(
        "SELECT id,head FROM sources WHERE tenant=? AND owner=? AND name=?",
        (*who, name),
    ).fetchone()


def publish(db, who, name, data, tables, config, base):
    validate(tables, config)
    cfg = json.dumps(config, sort_keys=True)
    version = digest(data + b"\x00" + cfg.encode())
    previous = head(db, who, name)
    if previous and previous["head"] == version:
        db.execute("UPDATE sources SET warning='' WHERE id=?", (previous["id"],))
        return version
    if (previous["head"] if previous else None) != base:
        raise ValueError("Source changed during preview. Preview it again.")
    encoded = json.dumps(tables)
    count = db.execute(
        "SELECT count(*) FROM sources WHERE tenant=?", (who[0],)
    ).fetchone()[0]
    if previous is None and count >= 40:
        raise ValueError("Company source limit reached (40 active sources).")
    used = db.execute(
        "SELECT coalesce(sum(length(r.original)+length(r.tables)),0) FROM revisions r JOIN sources s ON s.id=r.source WHERE s.tenant=?",
        (who[0],),
    ).fetchone()[0]
    if used + len(data) + len(encoded) > 48 * 1024 * 1024:
        raise ValueError("Company storage limit reached (48 MiB including history).")
    if previous:
        sid = previous["id"]
    else:
        sid = db.execute(
            "INSERT INTO sources(tenant,owner,name) VALUES(?,?,?)", (*who, name)
        ).lastrowid
    db.execute(
        "INSERT OR IGNORE INTO revisions VALUES(?,?,?,?,?,?)",
        (sid, version, now(), cfg, encoded, data),
    )
    db.execute("UPDATE sources SET head=?,warning='' WHERE id=?", (version, sid))
    audit(db, who, "publish", sid)
    return version


def current_report(db, who, ss=None):
    ss = sources(db, who) if ss is None else ss
    heads = {(s["id"], s["version"]) for s in ss}
    rules = {}
    for r in db.execute("SELECT * FROM rules WHERE tenant=? AND user=?", who):
        proof = json.loads(r["proof"])
        if all((p["id"], p["version"]) in heads for p in proof):
            rules[(r["supplier"], r["alias"])] = {
                "sku": r["sku"],
                "confirmed": r["confirmed"],
                "by": who[1],
                "proof": proof,
            }
    scope = db.execute(
        "SELECT scope FROM close_scopes WHERE tenant=? AND user=?", who
    ).fetchone()
    result = report(ss, rules, json.loads(scope[0]) if scope else None)
    result["generated"] = now()
    return result


def resolve(db, who, body, commit):
    ss = sources(db, who)
    current = current_report(db, who, ss)
    issue = next(
        (
            i
            for i in current["issues"]
            if i.get("alias") == body["alias"]
            and i.get("sku") == body["sku"]
            and i.get("supplier") == body["supplier"]
        ),
        None,
    )
    if any(
        r["supplier"] == body["supplier"] and r["sku"] == body["alias"]
        for r in current["lines"]
    ):
        raise ValueError("This alias is already an ordered SKU for this supplier.")
    if not issue:
        raise ValueError("The proposed alias is no longer present.")
    matches = [
        i
        for i in current["issues"]
        if i.get("alias") == body["alias"] and i.get("supplier") == body["supplier"]
    ]
    if len({i["sku"] for i in matches}) != 1:
        raise ValueError(
            "This alias points to multiple products. Correct the source identifiers."
        )
    refs = {(e["source"], e["version"]) for i in matches for e in i["evidence"]}
    for row in current["lines"]:
        if row["supplier"] == body["supplier"] and row["sku"] == body["sku"]:
            refs.update((e["source"], e["version"]) for e in row["evidence"])
    proof = [
        {"id": s["id"], "source": s["name"], "version": s["version"]}
        for s in ss
        if (s["name"], s["version"]) in refs
    ]
    db.execute(
        "INSERT OR REPLACE INTO rules VALUES(?,?,?,?,?,?,?)",
        (*who, body["supplier"], body["alias"], body["sku"], json.dumps(proof), now()),
    )
    result = current_report(db, who, ss)
    if commit:
        audit(db, who, "confirm-alias")
    else:
        db.rollback()
    return result

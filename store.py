import hashlib
import json
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import inventory
import inventory_mappings
import inventory_identity
import inventory_movement
import security_controls
from engine import report, validate


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def initialize(path):
    with closing(connect(path)) as db, db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS accounts(tenant TEXT,user TEXT,token TEXT UNIQUE,PRIMARY KEY(tenant,user));
        CREATE TABLE IF NOT EXISTS account_key_state(tenant TEXT,user TEXT,expires_at TEXT,revoked_at TEXT,PRIMARY KEY(tenant,user),FOREIGN KEY(tenant,user) REFERENCES accounts(tenant,user) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT,owner TEXT,name TEXT,head TEXT,warning TEXT DEFAULT '',UNIQUE(tenant,owner,name));
        CREATE TABLE IF NOT EXISTS revisions(source INTEGER REFERENCES sources ON DELETE CASCADE,version TEXT,refreshed TEXT,config TEXT,tables TEXT,original BLOB,PRIMARY KEY(source,version));
        CREATE TABLE IF NOT EXISTS grants(source INTEGER REFERENCES sources ON DELETE CASCADE,user TEXT,accepted INTEGER DEFAULT 0,PRIMARY KEY(source,user));
        CREATE TABLE IF NOT EXISTS rules(tenant TEXT,user TEXT,supplier TEXT,alias TEXT,sku TEXT,proof TEXT,confirmed TEXT,PRIMARY KEY(tenant,user,supplier,alias));
        CREATE TABLE IF NOT EXISTS views(tenant TEXT,user TEXT,name TEXT,criteria TEXT,PRIMARY KEY(tenant,user,name));
        CREATE TABLE IF NOT EXISTS catalog_entries(tenant TEXT NOT NULL,user TEXT NOT NULL,source INTEGER NOT NULL REFERENCES sources ON DELETE CASCADE,origin TEXT NOT NULL,collection TEXT NOT NULL,tags TEXT NOT NULL,PRIMARY KEY(tenant,user,source));
        CREATE TABLE IF NOT EXISTS analysis_definitions(tenant TEXT,user TEXT,name TEXT,source INTEGER NOT NULL REFERENCES sources ON DELETE CASCADE,layout TEXT NOT NULL,settings TEXT NOT NULL,PRIMARY KEY(tenant,user,name));
        CREATE TABLE IF NOT EXISTS close_scopes(tenant TEXT,user TEXT,scope TEXT,PRIMARY KEY(tenant,user));
        CREATE TABLE IF NOT EXISTS audit(tenant TEXT,user TEXT,action TEXT,source INTEGER,at TEXT);
        CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT,user TEXT,saved TEXT,report TEXT);
        CREATE TABLE IF NOT EXISTS snapshot_inputs(snapshot INTEGER REFERENCES snapshots ON DELETE CASCADE,source INTEGER REFERENCES sources ON DELETE CASCADE,PRIMARY KEY(snapshot,source));
        CREATE TRIGGER IF NOT EXISTS forget_snapshots BEFORE DELETE ON sources BEGIN DELETE FROM snapshots WHERE id IN (SELECT snapshot FROM snapshot_inputs WHERE source=OLD.id); END;
        """)
        inventory.initialize(db)
        inventory_mappings.initialize(db)
        inventory_identity.initialize(db)
        inventory_movement.initialize(db)
        security_controls.initialize(db)


def issue(db, tenant, user, *, ttl_days=None):
    if ttl_days is not None and (type(ttl_days) is not int or not 1 <= ttl_days <= 365):
        raise ValueError("Key lifetime must be between 1 and 365 days.")
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(UTC) + timedelta(days=ttl_days)).isoformat(
        timespec="seconds"
    ) if ttl_days is not None else None
    db.execute(
        "INSERT INTO accounts VALUES(?,?,?) ON CONFLICT(tenant,user) DO UPDATE SET token=excluded.token",
        (tenant, user, digest(token.encode())),
    )
    db.execute(
        """INSERT INTO account_key_state(tenant,user,expires_at,revoked_at)
        VALUES (?,?,?,NULL) ON CONFLICT(tenant,user) DO UPDATE SET
        expires_at=excluded.expires_at,revoked_at=NULL""",
        (tenant, user, expires),
    )
    audit(db, (tenant, user), "key-issued")
    return token


def revoke_key(db, tenant, user):
    exists = db.execute(
        "SELECT 1 FROM accounts WHERE tenant=? AND user=?", (tenant, user)
    ).fetchone()
    if not exists:
        return False
    db.execute(
        """INSERT INTO account_key_state(tenant,user,expires_at,revoked_at)
        VALUES (?,?,NULL,?) ON CONFLICT(tenant,user) DO UPDATE SET
        revoked_at=excluded.revoked_at""",
        (tenant, user, now()),
    )
    audit(db, (tenant, user), "key-revoked")
    return True


def authenticate(db, token, *, require_expiry=False):
    return db.execute(
        """SELECT a.tenant,a.user FROM accounts a
           LEFT JOIN account_key_state k ON k.tenant=a.tenant AND k.user=a.user
           WHERE a.token=? AND k.revoked_at IS NULL
           AND (k.expires_at IS NULL OR k.expires_at > ?)
           AND (?=0 OR k.expires_at IS NOT NULL)""",
        (digest(token.encode()), now(), int(require_expiry)),
    ).fetchone()


def key_status(db):
    """Server-console summary only; never selects token digests or user names."""
    moment = now()
    return dict(db.execute("""SELECT COUNT(*) AS total,
        COUNT(CASE WHEN k.revoked_at IS NOT NULL THEN 1 END) AS revoked,
        COUNT(CASE WHEN k.revoked_at IS NULL AND k.expires_at IS NULL THEN 1 END) AS no_expiry,
        COUNT(CASE WHEN k.revoked_at IS NULL AND k.expires_at <= ? THEN 1 END) AS expired,
        COUNT(CASE WHEN k.revoked_at IS NULL AND k.expires_at > ? THEN 1 END) AS active_expiring
        FROM accounts a LEFT JOIN account_key_state k ON a.tenant=k.tenant AND a.user=k.user""",
        (moment, moment)).fetchone())


def digest(b):
    return hashlib.sha256(b).hexdigest()


def visible(db, who, source_id=None):
    return db.execute(
        """SELECT s.*,r.refreshed,r.config,r.tables FROM sources s JOIN revisions r ON r.source=s.id AND r.version=s.head
        WHERE s.tenant=? AND (s.owner=? OR EXISTS(SELECT 1 FROM grants g WHERE g.source=s.id AND g.user=? AND g.accepted=1)) AND (? IS NULL OR s.id=?) ORDER BY s.id""",
        (*who, who[1], source_id, source_id),
    ).fetchall()


CATALOG_ORIGINS = {"aws-quick", "excel", "sql", "file"}


def validate_catalog(entry):
    if not isinstance(entry, dict) or set(entry) != {"origin", "collection", "tags"}:
        raise ValueError("Supply a source type, collection and tags.")
    origin, collection, tags = entry["origin"], entry["collection"], entry["tags"]
    if not isinstance(origin, str) or origin not in CATALOG_ORIGINS:
        raise ValueError("Choose a supported source type.")
    if not isinstance(collection, str) or len(collection.strip()) > 80 or (
        collection.strip() and not collection.strip().isprintable()
    ):
        raise ValueError("Use a printable collection name of up to 80 characters.")
    if not isinstance(tags, list) or len(tags) > 12:
        raise ValueError("Use at most 12 tags.")
    unique = {}
    for value in tags:
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 32 or not value.strip().isprintable():
            raise ValueError("Tags must be printable and 1 to 32 characters.")
        unique.setdefault(value.strip().casefold(), value.strip())
    return {"origin": origin, "collection": collection.strip(), "tags": list(unique.values())}


def set_catalog_entry(db, who, sid, entry):
    if type(sid) is not int or not 1 <= sid < 2**63:
        raise ValueError("Select a source.")
    if not visible(db, who, sid):
        raise PermissionError()
    entry = validate_catalog(entry)
    db.execute(
        """INSERT INTO catalog_entries (tenant,user,source,origin,collection,tags)
        VALUES(?,?,?,?,?,?) ON CONFLICT(tenant,user,source) DO UPDATE SET
        origin=excluded.origin,collection=excluded.collection,tags=excluded.tags""",
        (*who, sid, entry["origin"], entry["collection"], json.dumps(entry["tags"])),
    )
    return entry


def catalog_entries(db, who):
    return {
        r["source"]: {"origin": r["origin"], "collection": r["collection"], "tags": json.loads(r["tags"])}
        for r in db.execute("SELECT source,origin,collection,tags FROM catalog_entries WHERE tenant=? AND user=?", who)
    }


def default_catalog(name, config):
    if config.get("connector") in ("sqlite", "postgresql"):
        origin = "sql"
    else:
        origin = "excel" if name.lower().endswith(".xlsx") else "file"
    return {"origin": origin, "collection": "", "tags": []}


def sources(db, who):
    metadata = catalog_entries(db, who)
    result = []
    for r in visible(db, who):
        config = json.loads(r["config"])
        result.append({
            "id": r["id"], "name": r["name"], "owner": r["owner"],
            "version": r["head"], "refreshed": r["refreshed"], "warning": r["warning"],
            "config": config, "tables": json.loads(r["tables"]),
            "catalog": metadata.get(r["id"], default_catalog(r["name"], config)),
        })
    return result


def source_versions(db, who, sid):
    visible_sources = visible(db, who, sid)
    if not visible_sources:
        raise PermissionError()
    head_version = visible_sources[0]["head"]
    return [
        {"version": row["version"], "imported": row["refreshed"],
         "size_bytes": row["size_bytes"], "active": row["version"] == head_version}
        for row in db.execute(
            """SELECT version,refreshed,length(original) AS size_bytes
               FROM revisions WHERE source=? ORDER BY (version=?) DESC, refreshed DESC, rowid DESC
               LIMIT 100""",
            (sid, head_version),
        )
    ]


def analysis_definitions(db, who):
    return [
        dict(row)
        for row in db.execute(
            """SELECT a.name, a.source AS source_id, s.name AS source
            FROM analysis_definitions a JOIN sources s ON s.id=a.source
            WHERE a.tenant=? AND a.user=? AND s.tenant=a.tenant AND
            (s.owner=a.user OR EXISTS (SELECT 1 FROM grants g
            WHERE g.source=s.id AND g.user=a.user AND g.accepted=1))
            ORDER BY a.name""",
            who,
        )
    ]


def save_analysis_definition(db, who, name, source, layout, settings):
    if db.execute(
        "SELECT 1 FROM analysis_definitions WHERE tenant=? AND user=? AND name=?",
        (*who, name),
    ).fetchone():
        raise ValueError("An analysis already uses that name. Choose a different name.")
    if db.execute(
        "SELECT COUNT(*) FROM analysis_definitions WHERE tenant=? AND user=?", who
    ).fetchone()[0] >= 40:
        raise ValueError("Saved analysis limit reached (40 per user).")
    db.execute(
        """INSERT INTO analysis_definitions(tenant,user,name,source,layout,settings)
        VALUES(?,?,?,?,?,?)""",
        (*who, name, source, layout, json.dumps(settings)),
    )
    audit(db, who, "save-analysis", source)


def get_analysis_definition(db, who, name):
    definition = db.execute(
        """SELECT source,layout,settings FROM analysis_definitions
        WHERE tenant=? AND user=? AND name=?""",
        (*who, name),
    ).fetchone()
    if definition is None:
        raise LookupError()
    return definition


def delete_analysis_definition(db, who, name):
    definition = get_analysis_definition(db, who, name)
    db.execute(
        "DELETE FROM analysis_definitions WHERE tenant=? AND user=? AND name=?",
        (*who, name),
    )
    audit(db, who, "delete-analysis", definition["source"])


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
    if previous:
        previous_config = json.loads(db.execute(
            "SELECT config FROM revisions WHERE source=? AND version=?",
            (previous["id"], previous["head"])).fetchone()[0])
        if previous_config.get("approved_feed") is not None and config.get("approved_feed") is None:
            raise ValueError("This name is reserved for an approved scheduled feed. Import a separate name.")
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

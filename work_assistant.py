"""Governed, data-minimizing work assistant for Omni's existing read-only workflows.

Only fixed server-owned templates may run. No prompts, shell, network, provider
credentials, or arbitrary tools are accepted. The caller owns the transaction.
"""

import hashlib
import json

import inventory
import stock_review

TEMPLATES = {
    "catalog": ("Catalog health", ("catalog",)),
    "reconciliation": ("Purchasing close review", ("reconciliation",)),
    "inventory": ("Inventory exception review", ("inventory",)),
    "daily": ("Daily operations brief", ("catalog", "reconciliation", "inventory")),
}
STEPS = {
    "catalog": "Review accessible source versions and refresh warnings",
    "reconciliation": "Count purchase-order outcomes and unresolved exceptions using Omni's reconciliation engine",
    "inventory": "Summarize low, out-of-stock and overdue counts across assigned stores (7 days)",
}
POLICY_REVISION = "read-only-v1"
MAX_PENDING = 20
MAX_HISTORY = 100


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS work_jobs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant TEXT NOT NULL, user TEXT NOT NULL,
        template TEXT NOT NULL, fingerprint TEXT NOT NULL,
        policy TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending','completed','denied','stale')),
        created TEXT NOT NULL, updated TEXT NOT NULL,
        FOREIGN KEY(tenant,user) REFERENCES accounts(tenant,user) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS work_jobs_owner ON work_jobs(tenant,user,id DESC);
    """)


def _fingerprint(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str,
                           allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def templates():
    return [{"id": key, "label": label, "steps": [STEPS[s] for s in steps]}
            for key, (label, steps) in TEMPLATES.items()]


def collect(db, who, template):
    """Use the caller's existing access checks; return aggregate results and an input digest.

    Neither raw evidence nor results are persisted. A full report is fingerprinted
    with its generated timestamp removed to detect changed evidence without
    storing a second copy that could outlive a source grant.
    """
    import store  # avoid importing store during its own schema initialization

    if not isinstance(template, str) or template not in TEMPLATES:
        raise ValueError("Choose an available workflow.")
    results, witnesses = [], []
    _, steps = TEMPLATES[template]
    ss = store.sources(db, who) if any(s in steps for s in ("catalog", "reconciliation")) else []
    for step in steps:
        if step == "catalog":
            # Only metadata of currently accessible sources; no original bytes.
            state = [{k: s[k] for k in ("id", "version", "warning", "config", "catalog")}
                     for s in ss]
            counts = {"Accessible sources": len(ss),
                      "Refresh warnings": sum(bool(s["warning"]) for s in ss),
                      "Reference imports": sum(s["config"]["role"] == "reference" for s in ss)}
            witnesses.append([step, state])
        elif step == "reconciliation":
            report = store.current_report(db, who, ss)
            stable = {k: v for k, v in report.items() if k != "generated"}
            counts = {"Order lines": len(report["lines"]),
                      **{status: sum(row["status"] == status for row in report["lines"])
                         for status in ("Short", "Complete", "Over", "Review")},
                      "Exceptions": len(report["issues"]),
                      "Missing warehouse coverage": len(report["receipt_coverage"]["missing"]),
                      "Receipt coverage confirmed": "Yes" if report["receipt_coverage"]["complete"] else "No"}
            witnesses.append([step, stable])
        else:
            allowed = inventory.stores(db, who)
            reviewed = stock_review.review(db, allowed, {"days": 7})
            summary = reviewed["summary"]
            counts = {"Assigned stores": len(allowed), "Items reviewed": summary["rows"],
                      "Flagged items": summary["flagged"], "Out of stock": summary["out"],
                      "Low stock": summary["low"], "Overdue counts": summary["overdue"]}
            # Immutable count batches and access assignments detect input drift,
            # including changes beyond stock_review's first page of results.
            batches = [tuple(row) for row in db.execute(
                "SELECT id,store_id,source_id,source_version,counted_on FROM inventory_batches "
                "WHERE store_id IN (SELECT value FROM json_each(?)) ORDER BY id",
                (json.dumps([s["id"] for s in allowed]),),
            )]
            witnesses.append([step, allowed, batches, reviewed])
        results.append({"step": step, "label": STEPS[step], "metrics": counts})
    return results, _fingerprint([POLICY_REVISION, template, witnesses])


def _public(row):
    return {k: row[k] for k in ("id", "template", "status", "created", "updated")}


def board(db, who):
    jobs = db.execute("SELECT * FROM work_jobs WHERE tenant=? AND user=? "
                      "ORDER BY (status='pending') DESC,id DESC LIMIT ?",
                      (*who, MAX_HISTORY)).fetchall()
    return {"templates": templates(), "jobs": [_public(r) for r in jobs]}


def propose(db, who, body):
    import store

    if not isinstance(body, dict) or set(body) != {"template"}:
        raise ValueError("Select a workflow template; custom commands are not allowed.")
    template = body["template"]
    if not isinstance(template, str) or template not in TEMPLATES:
        raise ValueError("Choose an available workflow.")
    if db.execute("SELECT count(*) FROM work_jobs WHERE tenant=? AND user=? AND status='pending'",
                  who).fetchone()[0] >= MAX_PENDING:
        raise ValueError("Review or deny existing pending workflows first.")
    _, fingerprint = collect(db, who, template)
    timestamp = store.now()
    ident = db.execute("INSERT INTO work_jobs(tenant,user,template,fingerprint,policy,status,created,updated) "
                       "VALUES (?,?,?,?,?,'pending',?,?)",
                       (*who, template, fingerprint, POLICY_REVISION, timestamp, timestamp)).lastrowid
    store.audit(db, who, "work-assistant-proposed")
    return {"id": ident, "template": template, "status": "pending", "created": timestamp,
            "updated": timestamp}


def decide(db, who, body):
    import store

    if not isinstance(body, dict) or set(body) != {"id", "decision"}:
        raise ValueError("Choose one pending workflow and approve or deny it.")
    ident, decision = body["id"], body["decision"]
    if type(ident) is not int or not 1 <= ident < 2**63 or decision not in ("approve", "deny"):
        raise ValueError("Choose one pending workflow and approve or deny it.")
    row = db.execute("SELECT * FROM work_jobs WHERE tenant=? AND user=? AND id=?", (*who, ident)).fetchone()
    if row is None:
        raise PermissionError()
    if row["status"] != "pending":
        raise ValueError("This workflow has already been decided. Create a new proposal to run again.")
    results = None
    if decision == "deny":
        status = "denied"
    elif row["policy"] != POLICY_REVISION or row["template"] not in TEMPLATES:
        status = "stale"
    else:
        # Re-check permissions and evidence within the same transaction as the
        # decision. Do not run a changed proposal or disclose old results.
        candidate, fingerprint = collect(db, who, row["template"])
        if fingerprint != row["fingerprint"]:
            status = "stale"
        else:
            status, results = "completed", candidate
    timestamp = store.now()
    changed = db.execute("UPDATE work_jobs SET status=?,updated=? WHERE id=? AND tenant=? AND user=? "
                         "AND status='pending'", (status, timestamp, ident, *who)).rowcount
    if changed != 1:
        raise ValueError("This workflow has already been decided.")
    store.audit(db, who, "work-assistant-" + status)
    response = {"id": ident, "template": row["template"], "status": status,
                "created": row["created"], "updated": timestamp}
    if results is not None:
        response["sections"] = results
    return response

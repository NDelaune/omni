"""Maintains Omni's stable numbered directory of tracked project files."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import subprocess
from urllib.parse import quote

if __package__:
    from .package_release import include
else:
    from package_release import include

ROOT = Path(__file__).resolve().parents[1]
INDEX = "1/FILE-INDEX.json"
MAP = "1/PROJECT-MAP.md"

# IDs are assigned once, in this initial navigation order, then never recycled.
FIRST = [
    MAP, INDEX, "AGENTS.md", "README.md", "app.py", "store.py",
    "static/index.html", "static/app.js", "static/style.css", "extract.py",
    "engine.py", "inventory.py", "security_controls.py", "database_export.py",
    "data_relationships.py", "transform_studio.py",
]
PURPOSE = {
    MAP: "Start here: master file map, workflow routes, stable numbered labels.",
    INDEX: "Machine-readable ID-to-path registry; preserves retired labels.",
    "AGENTS.md": "Repository-specific working guidance for humans and coding agents.",
    "README.md": "Overview, installation, user-facing features, and documentation links.",
    "STATUS.md": "Delivery history, verification and remaining acceptance gates.",
    "COMPLETION-GUIDE.md": "Functional completion requirements and acceptance criteria.",
    "Start Omni.cmd": "Windows launcher; prepares the local environment and starts Omni.",
    ".gitignore": "Excludes local databases, logs, environment files and confidential exports.",
    ".dockerignore": "Limits Docker build context for isolated parser.",
    ".github/workflows/verify.yml": "GitHub Actions fixture, syntax, map and isolated-parser checks.",
    "Dockerfile.parser": "Container recipe for network-isolated parsing.",
    "requirements.txt": "Pinned Python runtime dependencies.",
    "app.py": "WSGI server, authenticated routes, access, imports and local/shared startup.",
    "store.py": "SQLite schema, account keys, access checks, source versions, audit and snapshots.",
    "static/index.html": "Browser shell, navigation, status and dialog containers.",
    "static/app.js": "All beginner-friendly screens, forms, request handling and dashboard rendering.",
    "static/style.css": "Layout, responsive styling, accessibility and visual design.",
    "extract.py": "Bounded extraction of spreadsheets, CSV, documents and structured records.",
    "engine.py": "Deterministic purchasing reconciliation, normalization and evidence calculations.",
    "analysis_tools.py": "Grouping, summaries, exact decimals and literal-cell Excel export.",
    "batch_import.py": "Independent reference-file batch import with no implicit replacement.",
    "database_export.py": "Preview and build portable SQLite tables with types and validated primary/foreign keys.",
    "data_relationships.py": "Read-only exact-key table relationship preview and mismatch diagnostics.",
    "transform_studio.py": "Preview and save new literal-text XLSX datasets with transformation provenance.",
    "inventory.py": "Store identity, access, count previews, saved inventory and history.",
    "inventory_correction.py": "Manager-reviewed reversal of erroneous count batches with audit trail.",
    "inventory_discrepancy.py": "Evidence-based expected versus actual count comparison.",
    "inventory_identity.py": "Approved alternate-item-code mappings and future-count provenance.",
    "inventory_mappings.py": "Saved spreadsheet column layouts for store counts.",
    "inventory_movement.py": "Approved movement ledger and expected-stock reconciliation.",
    "stock_balance.py": "Read-only cross-store balancing suggestions with donor limits.",
    "stock_review.py": "Inventory attention, recent counts and low-stock review.",
    "security_controls.py": "Strict request parsing, bounded quotas, authorization boundary, response headers and sampled detections.",
    "sql_snapshot.py": "Approved read-only relational database snapshot import.",
    "pilot_compare.py": "Independent purchasing-close reference comparison.",
    "scripts/package_release.py": "Build and verify allowlisted release ZIP and checksum manifest.",
    "scripts/sql_refresh_runner.py": "Scheduled read-only SQL refresh runner.",
    "scripts/verify_candidate.py": "Run synthetic release acceptance and 3,000-row import drill.",
    "scripts/workspace_backup.py": "Validate and restore consistent SQLite backups without overwriting.",
    "scripts/encrypted_backup.py": "Authenticated encrypted workspace backup, verification and offline recovery.",
    "scripts/storage_readiness.py": "Windows read-only check of selected BitLocker volume protection.",
    "scripts/approved_feed_runner.py": "Schedule approved SQL and local export snapshots with freshness and provenance checks.",
    "inventory_forecast.py": "Read-only reviewed stock-demand planning with evidence and uncertainty gates.",
    "document_converter.py": "Authorized version-pinned document conversion preview and eight-format downloads.",
    "large_file_jobs.py": "Opt-in local account-bound checked chunk upload and separate conversion jobs.",
    "scripts/benchmark_large_500.py": "Reproduce exact-size fictional 500 MiB HTTP benchmarks with independent readback and timing.",
    "tests/test_large_file_engine_500.py": "Check streaming limits, workbook sheet rollover and cancellation with fictional records.",
    "scripts/large_file_pilot.py": "Bounded disk-streaming CSV and flat JSON to SQLite, Excel and JSON worker.",
    "docs/HTTP-500MIB-RESULTS.json": "Machine-readable synthetic HTTP benchmark timings, checksums and resource measurements.",
    "docs/LARGE-CSV-LAB.md": "Opt-in dashboard flow, verified large upload and security boundaries.",
    "scripts/verify_conversion_matrix.py": "Independent synthetic 8-by-8 local HTTP matrix and output readback.",
    "docs/DOCUMENT-CONVERTER.md": "Input/output compatibility, preview steps, data preservation and limitations.",
    "docs/CONVERTER-BENCHMARK.md": "Measured 10,000-row conversion timings and exact value checks.",
    "docs/UPLOAD-BENCHMARK.md": "Exact 10 MiB upload and large workbook measurement with preserved safety limits.",
    "docs/ENCRYPTED-RECOVERY.md": "Encrypted archive credentials, verification, safe offline restore and limits.",
    "docs/LIVE-DATA-INTEGRATION.md": "Configure and test scheduled approved file and SQL feed imports.",
    "docs/INVENTORY-FORECAST.md": "Evidence requirements and deterministic store reorder planning assumptions.",
    "docs/CONNECTED-RECOVERY.md": "Manager and operator walkthrough for the connected recovery candidate.",
    "scripts/update_project_map.py": "Assign new labels and verify the Markdown/JSON project map is current.",
    "docs/BUSINESS-CONTROLS.md": "Import firewall, discrepancy detective and stock balancing.",
    "docs/DATA-ENGINEERING.md": "User guide to transform, relate and export datasets.",
    "docs/DATA-RELATIONSHIPS.md": "Exact matching, cardinality, duplicate and blank-key diagnostics.",
    "docs/DATA-TRANSFORMATION.md": "Transformation options, preview, ownership and provenance.",
    "docs/DATABASE-EXPORT.md": "SQLite export schema, primary/foreign keys, types and constraints.",
    "docs/FORMAT-QUALIFICATION.md": "Supported formats, limitations and qualification evidence.",
    "docs/INVENTORY-CORRECTIONS.md": "Reviewed count reversal and audit behavior.",
    "docs/KEY-LIFECYCLE.md": "Issue, expire, rotate and revoke individual access keys.",
    "docs/LOCAL-RECOVERY.md": "Local backup and restoration procedures.",
    "docs/MOVEMENT-LEDGER.md": "Review and import movement evidence; reconcile physical counts.",
    "docs/OMNI-QUICK-START.md": "Plain-language beginner quick start.",
    "docs/OMNI-TRAINING-FLOW.canvas": "Visual Obsidian Canvas training workflow.",
    "docs/OPERATIONS-CONTROLS.md": "Integrated identity, correction and movement-ledger design.",
    "docs/PRODUCT-IDENTITIES.md": "Review alternate codes and apply scoped future mappings.",
    "docs/RELEASE-CANDIDATE.md": "Release archive, validation and acceptance procedure.",
    "docs/SECURITY-HARDENING.md": "Implemented defensive controls and remaining deployment risks.",
    "docs/SHARED-STAGING.md": "Shared staging setup and acceptance checks.",
    "docs/SQL-REFRESH.md": "Read-only SQL refresh and operational rules.",
    "docs/STORE-ACCESS.md": "Store-specific owner, staff and manager access.",
    "docs/STORE-INVENTORY.md": "Three-step physical inventory count walkthrough.",
    "docs/STORE-PILOT.md": "Store pilot procedure and reviewer validation.",
    "docs/STORE-WORKFLOW.md": "Daily dashboard, smart import and item trend workflow.",
    "docs/STRUCTURED-IMPORT.md": "CSV, spreadsheet, JSON/XML and other structured inputs.",
    "examples/ANSWER-KEY.md": "Expected outputs for the bundled fictional reconciliation.",
    "examples/inventory/counts.csv": "Fictional store count rows; no real inventory.",
    "examples/pilot/README.md": "Synthetic two-close pilot setup and validation.",
    "examples/pilot/december-reference.csv": "Expected results of synthetic December reference close.",
    "examples/pilot/october-orders.csv": "Synthetic October purchase orders.",
    "examples/pilot/october-receipts-east.csv": "Synthetic October East warehouse receipts.",
    "examples/pilot/october-receipts-west.csv": "Synthetic October West warehouse receipts.",
    "examples/pilot/october-reference.csv": "Expected results of synthetic October reference close.",
    "examples/sales-export.csv": "Synthetic sales and returns export.",
    "examples/supplier-orders.csv": "Synthetic supplier order lines.",
    "examples/warehouse-receiving.xlsx": "Synthetic warehouse receiving workbook.",
    "tests/test_project_map.py": "Regression tests for stable IDs, retired entries, exact map and release inclusion.",
}

ROUTES = [
    ("Start or run the software", ["README.md", "Start Omni.cmd", "app.py", "store.py"]),
    ("Dashboard / visual UI", ["static/index.html", "static/app.js", "static/style.css", "tests/test_daily_dashboard.cjs"]),
    ("Import and clean data", ["extract.py", "batch_import.py", "transform_studio.py", "tests/test_transform_studio.py"]),
    ("Relate and export SQL", ["data_relationships.py", "database_export.py", "tests/test_data_engineering_pipeline.py", "docs/DATA-ENGINEERING.md"]),
    ("Convert business documents", ["document_converter.py", "docs/DOCUMENT-CONVERTER.md", "tests/test_document_converter.py", "scripts/verify_conversion_matrix.py"]),
    ("Large CSV / JSON streaming pilot", ["large_file_jobs.py", "scripts/large_file_pilot.py", "docs/LARGE-CSV-LAB.md", "tests/test_large_file_jobs.py", "tests/test_large_file_engine_500.py", "scripts/benchmark_large_500.py"]),
    ("Inventory and stock review", ["inventory.py", "stock_review.py", "stock_balance.py", "inventory_mappings.py"]),
    ("Product codes and corrections", ["inventory_identity.py", "inventory_correction.py", "inventory_movement.py", "inventory_discrepancy.py"]),
    ("Purchasing reconciliation", ["engine.py", "pilot_compare.py", "analysis_tools.py", "examples/ANSWER-KEY.md"]),
    ("Security and access", ["security_controls.py", "store.py", "docs/SECURITY-HARDENING.md", "tests/test_security_controls.py"]),
    ("Backup and release", ["scripts/encrypted_backup.py", "scripts/storage_readiness.py", "scripts/workspace_backup.py", "scripts/package_release.py", "docs/ENCRYPTED-RECOVERY.md"]),
    ("Scheduled feed integration", ["scripts/approved_feed_runner.py", "sql_snapshot.py", "scripts/sql_refresh_runner.py", "docs/LIVE-DATA-INTEGRATION.md"]),
    ("Inventory forecast", ["inventory_forecast.py", "inventory_movement.py", "stock_review.py", "docs/INVENTORY-FORECAST.md"]),
    ("Acceptance and next steps", ["COMPLETION-GUIDE.md", "STATUS.md", "docs/OPERATIONS-CONTROLS.md"]),
]

def valid_path(path):
    if not isinstance(path, str):
        raise ValueError("Paths must be strings.")
    p = PurePosixPath(path)
    if (not path or p.is_absolute() or any(x in ("", ".", "..") for x in p.parts)
            or p.as_posix() != path or "\\" in path or ":" in path or any(ord(c) < 32 for c in path)):
        raise ValueError(f"Invalid tracked path: {path!r}")
    return path


def category(path):
    if path.startswith("1/") or path == "AGENTS.md": return "Project directory"
    if path.startswith("static/"): return "Browser interface"
    if path.startswith("tests/"): return "Regression tests"
    if path.startswith("docs/") or path.endswith(".md") and not path.startswith("examples/"): return "Documentation"
    if path.startswith("examples/"): return "Synthetic fixtures"
    if path.startswith("scripts/"): return "Operations scripts"
    if path.startswith(".") or path in {"requirements.txt", "Dockerfile.parser", "Start Omni.cmd"}: return "Build/configuration"
    return "Application code"


def purpose(path):
    if path in PURPOSE:
        return PURPOSE[path]
    if path.startswith("tests/"):
        return "Synthetic regression coverage: " + Path(path).stem.removeprefix("test_").replace("_", " ").replace("test-", "").replace("-", " ") + "."
    return "Tracked project file; document its purpose when adding it."


def info(path):
    return {"path": path, "category": category(path), "purpose": purpose(path), "in_release": include(path)}


def validate_index(index):
    if index.get("schema") != 1 or type(index.get("next_id")) is not int or not isinstance(index.get("files"), list):
        raise ValueError("Invalid index format.")
    seen_ids, seen_paths = set(), set()
    for row in index["files"]:
        label, path, active = row["id"], valid_path(row["path"]), row["active"]
        if type(label) is not int or label < 1 or label in seen_ids or path in seen_paths or type(active) is not bool:
            raise ValueError("Duplicate or invalid labels, paths or status.")
        seen_ids.add(label)
        seen_paths.add(path)
    if index["next_id"] != max(seen_ids, default=0) + 1:
        raise ValueError("next_id must be one more than the highest reserved label.")


def reconcile(index, paths):
    validate_index(index)
    active = set(map(valid_path, paths))
    result = []
    seen = set()
    for row in index["files"]:
        path = row["path"]
        # Existing IDs remain unchanged; a removed path retains its reserved ID.
        result.append({"id": row["id"], "active": path in active, **info(path)})
        seen.add(path)
    next_id = index["next_id"]
    additions = active - seen
    order = [path for path in FIRST if path in additions]
    order.extend(sorted(additions - set(order), key=lambda s: (category(s), s.casefold(), s)))
    for path in order:
        result.append({"id": next_id, "active": True, **info(path)})
        next_id += 1
    return {"schema": 1, "next_id": next_id, "files": sorted(result, key=lambda r: r["id"])}


def paths_from_git(root):
    try:
        top = subprocess.check_output(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                                      stderr=subprocess.DEVNULL, text=True).strip()
        if Path(top).resolve() != root.resolve(): return None
        raw = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z"])
        return {p.decode("utf-8") for p in raw.split(b"\0") if p}
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None


def markdown(index):
    active = [r for r in index["files"] if r["active"]]
    by_path = {r["path"]: r for r in active}
    def ref(path):
        r = by_path[path]
        return f'**{r["id"]:04d}** [`{path}`](../{quote(path, safe="/")})'
    def esc(text): return text.replace("|", "\\|").replace("\n", " ")
    lines = [
        "# Folder 1 — Omni master project map",
        "",
        f"**{len(active)} active numbered files**. Labels begin at 0001 and are stable; they are references, not renamed files.",
        "Read this first before modifying the application. The authoritative machine-readable index is [FILE-INDEX.json](FILE-INDEX.json).",
        "",
        "## Start here",
        "",
        "Omni is a local-first business import, inventory, reconciliation and data-engineering workspace. Follow the existing module boundaries, protect actual business data, and test with synthetic inputs. Current release acceptance limits are in STATUS.md and docs/SECURITY-HARDENING.md.",
        "",
        "| Need to work on | Start with these numbered files |",
        "|---|---|",
    ]
    for title, paths in ROUTES:
        links = [ref(p) for p in paths if p in by_path]
        lines.append(f"| {title} | {'; '.join(links)} |")
    lines += [
        "", "## Full numbered directory", "",
        "Each entry shows its exact repository-relative location and responsibility. **Repo only** files are intentionally excluded from the packaged candidate. Test and synthetic fixtures remain clearly marked.", "",
        "| Label | File location | Purpose | Category | Packaging |", "|---:|---|---|---|---|",
    ]
    for r in active:
        path = r["path"]
        lines.append(f'| {r["id"]:04d} | [`{esc(path)}`](../{quote(path, safe="/")}) | {esc(r["purpose"])} | {r["category"]} | {"Release" if r["in_release"] else "Repo only"} |')
    retired = [r for r in index["files"] if not r["active"]]
    if retired:
        lines += ["", "## Retired labels (not reused)", ""]
        lines += [f'- {r["id"]:04d}: `{r["path"]}`' for r in retired]
    lines += [
        "", "## Folder overview", "",
    ]
    folders = {}
    for r in active:
        folder = str(PurePosixPath(r["path"]).parent)
        folders.setdefault(folder, []).append(f'{r["id"]:04d}')
    for name, ids in sorted(folders.items()):
        lines.append(f'- `{name}` — {len(ids)} files: {", ".join(ids)}')
    lines += [
        "", "## Keep the map updated", "",
        "Register new tracked files with Git before regenerating the map. Existing IDs never change for the same path; removed paths reserve their labels. A moved file receives a new ID, and the old one is retired.", "",
        "```sh",
        "python scripts/update_project_map.py --update",
        "python scripts/update_project_map.py --check",
        "```",
        "",
        "Do not add real workspaces, credentials, raw business exports, backups, runtime logs, caches, or dependency environments just to make them appear here. This index is for the project source tree only. In an extracted release, the map also lists repository-only configuration so agents can distinguish the full source tree from packaged files.",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--update", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()
    ip, mp = ROOT / INDEX, ROOT / MAP
    old = json.loads(ip.read_text(encoding="utf-8")) if ip.exists() else {"schema":1,"next_id":1,"files":[]}
    validate_index(old)
    paths = paths_from_git(ROOT)
    if paths is None:
        if args.update: raise SystemExit("Updating requires a Git checkout, not an extracted release.")
        manifest = ROOT / "RELEASE-MANIFEST.json"
        if not manifest.is_file(): raise SystemExit("No Git checkout or release manifest.")
        release_paths = set(json.loads(manifest.read_text(encoding="utf-8"))["files"])
        expected = {r["path"] for r in old["files"] if r["active"] and r["in_release"]}
        if release_paths != expected or any(not (ROOT / p).is_file() for p in expected):
            raise SystemExit("Release files do not match the numbered map.")
        new = old
    else:
        if INDEX not in paths or MAP not in paths: raise SystemExit("Stage both map files before updating.")
        new = reconcile(old, paths)
        missing = [p for p in paths if not (ROOT / p).is_file()]
        if missing: raise SystemExit("Tracked files missing from checkout: " + ", ".join(sorted(missing)))
    text = markdown(new)
    if args.update:
        ip.write_text(json.dumps(new, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
        mp.write_text(text, encoding="utf-8")
    elif new != old or not mp.is_file() or mp.read_text(encoding="utf-8") != text:
        raise SystemExit("Project map is stale. Run --update and review the changes.")
    print(f"Project map: {sum(r['active'] for r in new['files'])} active files; {len(new['files'])} labels reserved. {'Updated' if args.update else 'Verified'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

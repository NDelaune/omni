"""Build and check an offline Omni release-candidate bundle from a Git commit."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile


VERSION_PATTERN = re.compile(r"[0-9][0-9A-Za-z.-]{0,63}")
COMMIT_PATTERN = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_BUNDLE_BYTES = 64 * 1024 * 1024
MAX_FILES = 140
MANIFEST = "RELEASE-MANIFEST.json"
# A reviewed inclusion list keeps incidental tracked data out of release artifacts.
INCLUDE = frozenset("""
1/PROJECT-MAP.md
1/FILE-INDEX.json
AGENTS.md
scripts/update_project_map.py
COMPLETION-GUIDE.md
Dockerfile.parser
README.md
STATUS.md
Start Omni.cmd
analysis_tools.py
app.py
batch_import.py
docs/FORMAT-QUALIFICATION.md
docs/KEY-LIFECYCLE.md
docs/LOCAL-RECOVERY.md
docs/RELEASE-CANDIDATE.md
docs/SHARED-STAGING.md
docs/STRUCTURED-IMPORT.md
docs/STORE-INVENTORY.md
docs/STORE-ACCESS.md
docs/SQL-REFRESH.md
docs/STORE-PILOT.md
docs/OMNI-QUICK-START.md
docs/OMNI-TRAINING-FLOW.canvas
docs/STORE-WORKFLOW.md
docs/BUSINESS-CONTROLS.md
docs/PRODUCT-IDENTITIES.md
docs/INVENTORY-CORRECTIONS.md
docs/MOVEMENT-LEDGER.md
docs/OPERATIONS-CONTROLS.md
engine.py
examples/ANSWER-KEY.md
examples/pilot/README.md
examples/inventory/counts.csv
examples/pilot/december-reference.csv
examples/pilot/october-orders.csv
examples/pilot/october-receipts-east.csv
examples/pilot/october-receipts-west.csv
examples/pilot/october-reference.csv
examples/sales-export.csv
examples/supplier-orders.csv
examples/warehouse-receiving.xlsx
extract.py
inventory.py
inventory_discrepancy.py
inventory_mappings.py
inventory_identity.py
inventory_correction.py
inventory_movement.py
security_controls.py
database_export.py
data_relationships.py
transform_studio.py
docs/DATABASE-EXPORT.md
docs/DATA-RELATIONSHIPS.md
docs/DATA-TRANSFORMATION.md
docs/DATA-ENGINEERING.md
docs/SECURITY-HARDENING.md
stock_review.py
stock_balance.py
tests/test_daily_dashboard.cjs
pilot_compare.py
requirements.txt
scripts/package_release.py
scripts/workspace_backup.py
scripts/storage_readiness.py
scripts/encrypted_backup.py
scripts/approved_feed_runner.py
inventory_forecast.py
document_converter.py
scripts/verify_conversion_matrix.py
large_file_jobs.py
scripts/large_file_pilot.py
scripts/benchmark_large_500.py
docs/LARGE-CSV-LAB.md
docs/HTTP-500MIB-RESULTS.json
docs/DOCUMENT-CONVERTER.md
docs/CONVERTER-BENCHMARK.md
docs/UPLOAD-BENCHMARK.md
docs/ENCRYPTED-RECOVERY.md
docs/LIVE-DATA-INTEGRATION.md
docs/INVENTORY-FORECAST.md
docs/CONNECTED-RECOVERY.md
scripts/verify_candidate.py
scripts/sql_refresh_runner.py
sql_snapshot.py
static/app.js
static/index.html
static/style.css
store.py
""".strip().splitlines())
TEST_NAME = re.compile(r"tests/test_[A-Za-z0-9_]+\.py")
REQUIRED = frozenset({
    "app.py", "engine.py", "store.py", "analysis_tools.py", "extract.py", "1/PROJECT-MAP.md", "1/FILE-INDEX.json", "AGENTS.md", "scripts/update_project_map.py",
    "sql_snapshot.py", "inventory.py", "inventory_discrepancy.py", "inventory_mappings.py", "inventory_identity.py", "inventory_correction.py", "inventory_movement.py", "security_controls.py", "database_export.py", "data_relationships.py", "transform_studio.py", "stock_review.py", "stock_balance.py", "batch_import.py", "Start Omni.cmd", "requirements.txt", "static/app.js",
    "static/index.html", "static/style.css", "tests/test_workspace.py",
    "scripts/encrypted_backup.py", "scripts/storage_readiness.py", "scripts/approved_feed_runner.py", "inventory_forecast.py",
    "document_converter.py", "scripts/verify_conversion_matrix.py", "docs/DOCUMENT-CONVERTER.md",
    "large_file_jobs.py", "scripts/large_file_pilot.py", "docs/LARGE-CSV-LAB.md",
    "docs/ENCRYPTED-RECOVERY.md", "docs/LIVE-DATA-INTEGRATION.md", "docs/INVENTORY-FORECAST.md", "docs/CONNECTED-RECOVERY.md",
    "examples/ANSWER-KEY.md", "examples/warehouse-receiving.xlsx",
    "examples/sales-export.csv", "examples/supplier-orders.csv",
})


def include(path):
    return path in INCLUDE or TEST_NAME.fullmatch(path) is not None


def git(root, *args):
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, check=False,
    )
    if result.returncode:
        raise ValueError("Git could not read the requested commit or one of its blobs.")
    return result.stdout


def digest(data):
    return hashlib.sha256(data).hexdigest()


def digest_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write_entry(z, name, payload):
    info = zipfile.ZipInfo(name)  # fixed DOS timestamp gives reproducible metadata
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    z.writestr(info, payload, compresslevel=9)


def snapshot(root, ref):
    commit = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    if not COMMIT_PATTERN.fullmatch(commit):
        raise ValueError("Invalid Git commit identifier.")
    entries = {}
    for row in git(root, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0"):
        if not row:
            continue
        meta, raw_path = row.split(b"\t", 1)
        mode, kind, sha = meta.decode("ascii").split()
        path = raw_path.decode("utf-8", errors="surrogateescape")
        if not include(path):
            continue
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise ValueError(f"Release input must be a regular Git file: {path}")
        entries[path] = sha
    if REQUIRED - entries.keys():
        raise ValueError("Required release files are missing: " + ", ".join(sorted(REQUIRED - entries.keys())))
    if len(entries) > MAX_FILES or len({p.lower() for p in entries}) != len(entries):
        raise ValueError("Unexpected file count or case-colliding paths.")
    return commit, entries


def build(root, ref, version, out):
    if not VERSION_PATTERN.fullmatch(version) or ".." in version or version.endswith("."):
        raise ValueError("Use a version label such as 0.1.0-rc.1.")
    commit, entries = snapshot(root, ref)
    stem = "omni-" + version
    target = out / (stem + ".zip")
    sidecar = out / (target.name + ".sha256")
    if target.exists() or sidecar.exists():
        raise FileExistsError("Release bundle or checksum already exists.")
    with tempfile.TemporaryDirectory(prefix=".omni-package-", dir=out) as scratch:
        archive = Path(scratch) / target.name
        manifest = {"schema": 1, "product": "Omni", "version": version, "source_commit": commit,
                    "status": "release-candidate-not-approved", "files": {}}
        total = 0
        with zipfile.ZipFile(archive, "w") as z:
            for path, sha in sorted(entries.items()):
                size = int(git(root, "cat-file", "-s", sha))
                total += size
                if size > MAX_FILE_BYTES or total > MAX_BUNDLE_BYTES:
                    raise ValueError("Release source archive exceeds its size limits.")
                payload = git(root, "cat-file", "blob", sha)
                if len(payload) != size:
                    raise ValueError(f"Could not read the complete release input: {path}")
                manifest["files"][path] = {"sha256": digest(payload), "bytes": size}
                write_entry(z, stem + "/" + path, payload)
            write_entry(z, stem + "/" + MANIFEST,
                        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
        checksum = digest_file(archive)
        # Exclusive creation avoids overriding a concurrent or earlier candidate.
        with target.open("xb") as f, archive.open("rb") as a:
            shutil.copyfileobj(a, f)
        with sidecar.open("x", encoding="ascii", newline="\n") as f:
            f.write(checksum + "  " + target.name + "\n")
    return target, commit


def verify(path):
    if path.suffix != ".zip":
        raise ValueError("Expected an Omni ZIP bundle.")
    if path.stat().st_size > MAX_BUNDLE_BYTES + MAX_FILE_BYTES:
        raise ValueError("Release ZIP exceeds its size limit.")
    sidecar = path.with_name(path.name + ".sha256")
    if sidecar.stat().st_size > 512:
        raise ValueError("Invalid release checksum file.")
    parts = sidecar.read_text(encoding="ascii").strip().split("  ")
    if (len(parts) != 2 or parts[1] != path.name or
            not re.fullmatch(r"[0-9a-f]{64}", parts[0]) or digest_file(path) != parts[0]):
        raise ValueError("Release ZIP does not match its SHA-256 checksum.")
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        names = {i.filename for i in entries}
        if (len(entries) > MAX_FILES + 1 or len(entries) != len(names) or
                any(i.file_size > MAX_FILE_BYTES for i in entries) or
                sum(i.file_size for i in entries) > MAX_BUNDLE_BYTES + MAX_FILE_BYTES):
            raise ValueError("Unexpected release ZIP size or duplicate entries.")
        root = path.stem
        manifest = json.loads(z.read(root + "/" + MANIFEST))
        if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
            raise ValueError("Invalid release manifest.")
        version = manifest["version"]
        if (manifest["schema"] != 1 or manifest["product"] != "Omni" or
                manifest["status"] != "release-candidate-not-approved" or
                not VERSION_PATTERN.fullmatch(version) or ".." in version or
                version.endswith(".") or root != "omni-" + version or
                not COMMIT_PATTERN.fullmatch(manifest["source_commit"])):
            raise ValueError("Invalid release manifest metadata.")
        files = manifest["files"]
        if REQUIRED - files.keys() or names != {root + "/" + n for n in [*files, MANIFEST]}:
            raise ValueError("Release ZIP entries do not match the manifest.")
        for name, values in files.items():
            info = z.getinfo(root + "/" + name)
            if (not isinstance(values, dict) or not include(name) or
                    PurePosixPath(name).as_posix() != name or
                    stat.S_IFMT(info.external_attr >> 16) != stat.S_IFREG or
                    info.file_size != values["bytes"] or digest(z.read(info)) != values["sha256"]):
                raise ValueError("Release file validation failed.")
    return manifest


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="operation", required=True)
    b = commands.add_parser("build")
    b.add_argument("--root", type=Path, default=Path.cwd())
    b.add_argument("--ref", default="HEAD")
    b.add_argument("--version", required=True)
    b.add_argument("--output-dir", type=Path, required=True)
    v = commands.add_parser("verify")
    v.add_argument("archive", type=Path)
    args = p.parse_args(argv)
    try:
        if args.operation == "build":
            archive, commit = build(args.root, args.ref, args.version, args.output_dir)
            print(f"Created {archive.name} from {commit}; not production-approved.")
        else:
            manifest = verify(args.archive)
            print(f"Verified {len(manifest['files'])} files for commit {manifest['source_commit']}.")
    except (KeyError, OSError, RuntimeError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        p.exit(1, f"Omni package failed: {exc}\n")


if __name__ == "__main__":
    main()

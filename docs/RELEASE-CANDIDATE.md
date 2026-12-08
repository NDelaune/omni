# Local Omni release-candidate packaging

This is a reproducible **candidate**, not a deployment or buyer approval. Run the commands from a Git checkout with Python 3.11 or newer and Git installed. Choose a clean reviewed commit and an empty output directory outside the controlled business data folder.

```sh
mkdir -p /tmp/omni-release-check
python scripts/package_release.py build --ref HEAD --version 0.1.0-rc.1 --output-dir /tmp/omni-release-check
python scripts/package_release.py verify /tmp/omni-release-check/omni-0.1.0-rc.1.zip
```

On Windows, make an empty directory in an approved location, use that path in both commands, and substitute `py` for `python` if needed. The ZIP contains source, static assets, pinned dependencies, synthetic examples, tests, and a manifest with the exact commit, version, byte counts and SHA-256 hashes. The separate `.zip.sha256` detects changes to the ZIP. Keep it with the package, obtained from a trusted source. These hashes are not signatures and do not certify who published the package.

Only approved paths in the selected Git snapshot are bundled. Working-tree changes, workspaces, backups, business exports, credentials, ignored files and arbitrary tracked files outside the allowlist are not copied. Before packaging, review all committed content including approved paths; never commit real records or credentials anywhere. If you intentionally add a runtime module or document that should ship, extend the packaging list and confirm the exported package actually runs.

## Verify the extracted candidate

Extract a verified bundle into a fresh directory. Follow the included [README](../README.md) to install dependencies into a fresh environment and start the app against a new synthetic-only database. For example, on Linux/macOS:

```sh
cd /tmp/omni-release-check
python -m zipfile -e omni-0.1.0-rc.1.zip extracted
cd extracted/omni-0.1.0-rc.1
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python app.py --db /tmp/omni-release-check/synthetic.db
```

On Windows use `.venv\Scripts\python.exe` instead of `.venv/bin/python`, and create the synthetic database under your approved test directory. Select **Load example workspace**, confirm the documented supplier alias, verify the 24-unit shortage and unknown pack-size line, export the workbook, then restart and reopen the same synthetic database. The packaging tests require Git to create temporary synthetic repositories; the Omni app does not require Git to run.

## Upgrade and rollback

Keep the previous app bundle, verified checksum, and a [protected workspace backup](LOCAL-RECOVERY.md). Restore the backup into a new protected path and test the candidate there; never use the only live database for a dress rehearsal. For rollback, restart the earlier app bundle with a compatible independently restored copy, not a database changed by a later release. Record commit, OS, Python version, result, known limits, and owner sign-off separately. A packaged synthetic pass does not qualify a Mac, real purchasing close, or shared deployment.

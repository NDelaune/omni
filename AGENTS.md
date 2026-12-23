# Omni project guidance

Start with [Folder 1: Project map](1/PROJECT-MAP.md). Every tracked file has a stable number and purpose; the corresponding machine-readable index is [1/FILE-INDEX.json](1/FILE-INDEX.json). Use the map to identify the right module and applicable tests before editing. Do not rename functional files just to reflect numbered labels.

- Preserve originals, source version history, access boundaries, exact calculations and leading-zero identifiers.
- Test with synthetic data; do not commit actual exports, workspace databases, keys, credentials or logs.
- Work in a reviewed local branch or disposable checkout. Do not publish unless Nolan specifically authorizes it.
- New or retired files: add a short responsibility in the updater's PURPOSE dictionary for new files, stage intended changes, run `python scripts/update_project_map.py --update`, review the map diff, and run `python scripts/update_project_map.py --check` before committing. New files get the next unused label; existing IDs stay unchanged.
- Run relevant regression tests, the full suite where practical, JavaScript syntax and package verification. Report unverified environments and production acceptance gates.

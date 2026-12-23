"""Read-only, bounded relationships between two version-pinned imported tables."""
import json
from collections import defaultdict

import store

PREVIEW_LIMIT = 20
DIAGNOSTIC_LIMIT = 10
DISPLAY_COLUMNS = 5
DISPLAY_LENGTH = 160
MAX_ROWS = 12000


def clipped(value):
    return value if len(value) <= DISPLAY_LENGTH else value[:DISPLAY_LENGTH] + "..."


def column_label(header, index):
    return f"Column {index + 1}: {clipped(header[index]) or '(unnamed)'}"


def load(db, who, spec):
    if not isinstance(spec, dict) or type(spec.get("id")) is not int or not 1 <= spec["id"] < 2**63:
        raise ValueError("Choose an imported source.")
    allowed = store.visible(db, who, spec["id"])
    if not allowed:
        raise PermissionError()
    source = allowed[0]
    if not isinstance(spec.get("version"), str) or source["head"] != spec["version"]:
        raise ValueError("A source changed. Refresh the workspace and choose the columns again.")
    if source["warning"]:
        raise ValueError("An import has a refresh warning. Recheck the file before exploring relationships.")
    cfg = json.loads(source["config"])
    table = next((t for t in json.loads(source["tables"]) if t["name"] == cfg["table"]), None)
    if table is None or table["hidden"] or table["name"] in {"Pages", "Paragraphs"}:
        raise ValueError("Choose an imported file with a visible tabular selection.")
    header, end = cfg["header"], cfg["end"]
    if type(header) is not int or type(end) is not int or not (0 <= header < end <= len(table["rows"])):
        raise ValueError("Choose a valid header and range in the imported file.")
    if table["rows"][header]["excluded"] or table["rows"][header]["formulas"]:
        raise ValueError("Choose a literal, usable header row in the imported file.")
    rows = table["rows"][header + 1:end]
    if len(rows) > MAX_ROWS:
        raise ValueError("The selected source exceeds the relationship row limit.")
    fields = table["rows"][header]["values"]
    meta = {"id": source["id"], "name": source["name"], "table": table["name"],
            "version": source["head"], "columns": [{"index": i, "label": column_label(fields, i)}
                                                   for i in range(len(fields))],
            "selected_rows": len(rows)}
    return meta, fields, rows


def columns(db, who, body):
    return load(db, who, body)[0]


def cell(row, index):
    return row["values"][index] if index < len(row["values"]) else ""


def classify(rows, key):
    usable, groups, blanks, excluded, formula_keys = [], defaultdict(list), [], [], []
    for row in rows:
        if row["excluded"]:
            excluded.append(row)
            continue
        if str(key) in row["formulas"]:
            formula_keys.append(row)
            continue
        value = cell(row, key)
        usable.append((value, row))
        if not value.strip():
            blanks.append(row)
        else:
            groups[value].append(row)
    return usable, groups, blanks, excluded, formula_keys


def location_sample(rows):
    return [r["location"] for r in rows[:DIAGNOSTIC_LIMIT]]


def describe(meta, classified, other_groups):
    usable, groups, blanks, excluded, formulas = classified
    repeated = [(k, rows) for k, rows in groups.items() if len(rows) > 1]
    unmatched = [(k, rows) for k, rows in groups.items() if k not in other_groups]
    return {**meta, "usable_rows": len(usable), "blank_rows": len(blanks),
            "excluded_rows": len(excluded), "formula_key_rows": len(formulas),
            "duplicate_keys": len(repeated),
            "duplicate_rows": sum(len(rows) for _, rows in repeated),
            "unmatched_rows": sum(len(rows) for _, rows in unmatched),
            "duplicate_sample": [{"key": clipped(k), "rows": len(rr), "locations": location_sample(rr)}
                                 for k, rr in repeated[:DIAGNOSTIC_LIMIT]],
            "unmatched_sample": [{"key": clipped(k), "rows": len(rr), "locations": location_sample(rr)}
                                 for k, rr in unmatched[:DIAGNOSTIC_LIMIT]],
            "blank_sample": location_sample(blanks), "excluded_sample": location_sample(excluded),
            "formula_key_sample": location_sample(formulas)}


def preview(db, who, body):
    mode = body.get("cardinality")
    if mode not in ("one-to-one", "many-to-one"):
        raise ValueError("Choose one-to-one or many-to-one matching.")
    left, right = body.get("left"), body.get("right")
    lm, lh, lr = load(db, who, left)
    rm, rh, rr = load(db, who, right)
    if lm["id"] == rm["id"]:
        raise ValueError("Choose two different imported sources.")
    lk, rk = left.get("key"), right.get("key")
    if type(lk) is not int or type(rk) is not int or not 0 <= lk < len(lh) or not 0 <= rk < len(rh):
        raise ValueError("Select a valid key column in each table.")

    lc, rc = classify(lr, lk), classify(rr, rk)
    groups_l, groups_r = lc[1], rc[1]
    ls, rs = describe(lm, lc, groups_r), describe(rm, rc, groups_l)
    ls["key_label"], rs["key_label"] = column_label(lh, lk), column_label(rh, rk)
    reasons = []
    if rs["duplicate_keys"]:
        reasons.append("The right table has repeated nonblank keys. Remove ambiguity before joining.")
    if mode == "one-to-one" and ls["duplicate_keys"]:
        reasons.append("One-to-one requires unique nonblank keys on the left as well.")
    blocked = bool(reasons)
    li = [i for i in range(len(lh)) if i != lk][:DISPLAY_COLUMNS]
    ri = [i for i in range(len(rh)) if i != rk][:DISPLAY_COLUMNS]
    results = []
    matched = 0
    if not blocked:
        for key, row in lc[0]:
            hit = groups_r.get(key, []) if key.strip() else []
            matched += bool(hit)
            if len(results) >= PREVIEW_LIMIT:
                continue
            target = hit[0] if hit else None
            results.append({"key": clipped(key), "left_location": row["location"],
                            "right_location": target["location"] if target else None,
                            "left_values": [clipped(cell(row, i)) for i in li],
                            "right_values": [clipped(cell(target, i)) if target else None for i in ri],
                            "status": "matched" if target else ("blank key" if not key.strip() else "unmatched")})
    return {"cardinality": mode, "left": ls, "right": rs, "blocked": blocked,
            "reasons": reasons, "matched_rows": None if blocked else matched,
            "unmatched_left_rows": ls["unmatched_rows"], "unmatched_right_rows": rs["unmatched_rows"],
            "result_rows": None if blocked else len(lc[0]),
            "left_fields": [column_label(lh, i) for i in li],
            "right_fields": [column_label(rh, i) for i in ri],
            "preview": results, "preview_limit": PREVIEW_LIMIT,
            "diagnostic_limit": DIAGNOSTIC_LIMIT, "display_length": DISPLAY_LENGTH}

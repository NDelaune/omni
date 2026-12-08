"""Compare a buyer's independent close with Omni's JSON export. Offline only."""
import argparse
import csv
import json
import os
import re
from decimal import Decimal, localcontext
from pathlib import Path

FIELDS = ("supplier", "po", "line", "sku", "outstanding", "unit")
KEY = FIELDS[:3]
MAX_FILE = 64 * 1024 * 1024
RE_AMOUNT = re.compile(r"-?\d{1,40}(?:\.\d{1,8})?\Z")


def amount(value):
    if not isinstance(value, str) or not RE_AMOUNT.fullmatch(value.strip()):
        raise ValueError("Expected a decimal quantity in base units.")
    return Decimal(value.strip())


def number(value, *, source):
    if value is None and source == "Omni":
        return None
    if source == "Reference" and isinstance(value, str) and value.strip().casefold() == "unknown":
        return None
    return amount(value)


def index(rows, source):
    indexed = {}
    for line, row in enumerate(rows, 2 if source == "Reference" else 1):
        if not isinstance(row, dict):
            raise ValueError(f"{source} row {line}: expected named fields.")
        try:
            identity = tuple(row[k].strip() for k in (*KEY, "sku"))
            if not all(identity):
                raise ValueError("Missing supplier, PO, line or SKU.")
            if source == "Reference" and row["unit"].strip().casefold() not in {
                "unit", "units", "each", "ea"
            }:
                raise ValueError("Reference quantities must already be in base units.")
            outstanding = number(row["outstanding"], source=source)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{source} row {line}: {exc}") from exc
        if identity[:3] in indexed:
            raise ValueError(f"{source} row {line}: duplicate supplier/PO/line key.")
        indexed[identity[:3]] = (identity[3], outstanding)
    return indexed


def compare(reference, omni, tolerance):
    if not tolerance.is_finite() or tolerance < 0:
        raise ValueError("Materiality tolerance must be a finite nonnegative quantity.")
    expected = index(reference, "Reference")
    if not expected:
        raise ValueError("A buyer reference with at least one line is required.")
    if not isinstance(omni, dict) or not isinstance(omni.get("lines"), list):
        raise ValueError("Use a JSON reconciliation export from Omni Reports.")
    actual = index(omni["lines"], "Omni")
    coverage = omni.get("receipt_coverage")
    complete = isinstance(coverage, dict) and coverage.get("complete") is True
    counts = dict.fromkeys((
        "exact", "expected_unknown", "within_tolerance", "material_difference",
        "missing_in_omni", "omni_only", "sku_mismatch", "unknown_mismatch",
    ), 0)
    exceptions = []
    with localcontext() as ctx:
        ctx.prec = 52
        for key in sorted(expected.keys() | actual.keys()):
            esku, eq = expected.get(key, (None, None))
            asku, aq = actual.get(key, (None, None))
            delta = aq - eq if eq is not None and aq is not None else None
            if key not in actual:
                status = "missing_in_omni"
            elif key not in expected:
                status = "omni_only"
            elif esku != asku:
                status = "sku_mismatch"
            elif (eq is None) != (aq is None):
                status = "unknown_mismatch"
            elif eq is None:
                status = "expected_unknown"
            elif delta == 0:
                status = "exact"
            elif abs(delta) <= tolerance:
                status = "within_tolerance"
            else:
                status = "material_difference"
            counts[status] += 1
            if status not in ("exact", "expected_unknown"):
                exceptions.append({
                    **dict(zip(KEY, key)), "expected_sku": esku, "omni_sku": asku,
                    "expected_outstanding": eq, "omni_outstanding": aq,
                    "delta_omni_minus_expected": delta, "status": status,
                })
    reasons = [
        key for key in ("material_difference", "missing_in_omni", "omni_only",
                        "sku_mismatch", "unknown_mismatch")
        if counts[key]
    ]
    if not complete:
        reasons.append("receipt_coverage_not_confirmed")
    return {
        "reference_lines": len(expected), "omni_lines": len(actual),
        "compared_keys": len(expected.keys() | actual.keys()),
        "unit": "base units", "materiality_tolerance": tolerance,
        "receipt_coverage_complete": complete,
        "machine_checks": "blocked" if reasons else "passed",
        "blockers": reasons, "counts": counts, "exceptions": exceptions,
        "buyer_signoff": "not assessed",
    }


def read_inputs(reference, report):
    for p in (reference, report):
        if not p.is_file() or p.stat().st_size > MAX_FILE:
            raise ValueError("Inputs must be ordinary files no larger than 64 MiB.")
    with reference.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not set(FIELDS).issubset(reader.fieldnames) or len(
            set(reader.fieldnames)
        ) != len(reader.fieldnames):
            raise ValueError("Reference CSV needs unique headers: " + ", ".join(FIELDS))
        expected = list(reader)
    with report.open(encoding="utf-8-sig") as f:
        return expected, json.load(f)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New JSON file in the controlled workspace.")
    parser.add_argument("--tolerance", default="0", help="Buyer-approved difference in base units.")
    args = parser.parse_args(argv)
    try:
        rows, report = read_inputs(args.reference, args.report)
        result = compare(rows, report, amount(args.tolerance))
        payload = json.dumps(result, default=str, ensure_ascii=False, indent=2)
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload + "\n")
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    print(f"Machine checks: {result['machine_checks']}; buyer sign-off not assessed.")
    return int(bool(result["blockers"]))


if __name__ == "__main__":
    raise SystemExit(main())

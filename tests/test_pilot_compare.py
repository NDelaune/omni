import csv
import json
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from pilot_compare import compare

ROOT = Path(__file__).resolve().parents[1]


def row(line, outstanding, sku="00042"):
    return {"supplier": "Example", "po": "PO-10", "line": line, "sku": sku,
            "outstanding": outstanding, "unit": "units"}


def export(lines, complete=True):
    return {"lines": lines, "receipt_coverage": {"complete": complete}}


class PilotCompareTests(unittest.TestCase):
    def test_disagreements_cannot_cancel_and_one_sided_lines_are_visible(self):
        result = compare(
            [row("10", "5"), row("20", "5"), row("30", "0"), row("40", "0")],
            export([row("10", "10"), row("20", "0"), row("40", "0", "42"), row("50", "0")]),
            Decimal("1"),
        )
        self.assertEqual(result["machine_checks"], "blocked")
        self.assertCountEqual(result["blockers"],
                              ["material_difference", "missing_in_omni", "omni_only", "sku_mismatch"])
        self.assertEqual(result["counts"]["material_difference"], 2)
        self.assertEqual(result["compared_keys"], 5)

    def test_unknown_and_tolerance_are_not_exact_matches(self):
        expected = [row("10", "Unknown"), row("20", "2.0"), row("30", "-2")]
        actual = [row("10", None), row("20", "2.10"), row("30", "-2.0")]
        result = compare(expected, export(actual), Decimal(".1"))
        self.assertEqual(result["machine_checks"], "passed")
        self.assertEqual(result["counts"]["exact"], 1)
        self.assertEqual(result["counts"]["expected_unknown"], 1)
        self.assertEqual(result["counts"]["within_tolerance"], 1)
        self.assertEqual(result["exceptions"][0]["delta_omni_minus_expected"], Decimal(".1"))
        self.assertEqual(result["buyer_signoff"], "not assessed")
        blocked = compare(expected, export(actual, False), Decimal(".1"))
        self.assertEqual(blocked["blockers"], ["receipt_coverage_not_confirmed"])
        actual[0]["outstanding"] = "0"
        self.assertEqual(compare(expected, export(actual), Decimal(".1"))["blockers"],
                         ["unknown_mismatch"])

    def test_rejects_duplicate_and_non_base_unit_reference(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compare([row("1", "0"), row("1", "0")], export([]), Decimal(0))
        with self.assertRaisesRegex(ValueError, "base units"):
            compare([{**row("1", "1"), "unit": "case"}], export([]), Decimal(0))

    def test_cli_protects_existing_output_and_signals_blocked_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reference, actual, result = (root / n for n in ("ref.csv", "omni.json", "result.json"))
            expected = row("10", "1")
            with reference.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=expected)
                writer.writeheader()
                writer.writerow(expected)
            actual.write_text(json.dumps(export([row("10", "0")])), encoding="utf-8")
            cmd = [sys.executable, str(ROOT / "pilot_compare.py"), "--reference", str(reference),
                   "--report", str(actual), "--output", str(result)]
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            before = result.read_bytes()
            self.assertEqual(json.loads(before)["blockers"], ["material_difference"])
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
            self.assertEqual(result.read_bytes(), before)

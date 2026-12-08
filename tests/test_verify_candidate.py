import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CandidateVerification(unittest.TestCase):
    def test_synthetic_drill_covers_recovery_and_successful_retry(self):
        run = subprocess.run(
            [sys.executable, str(ROOT / "scripts/verify_candidate.py"), "--rows", "12"],
            cwd=ROOT, capture_output=True, text=True, timeout=90,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        data = json.loads(run.stdout)
        self.assertEqual(data["data"], "synthetic only")
        self.assertEqual(data["checks"]["pilot_size_workbook"]["rows"], 12)
        for name in ("cancelled_upload_keeps_active_version",
                     "oversize_replacement_keeps_active_version",
                     "restart_and_reopen", "complete_retry_publishes_new_version"):
            self.assertEqual(data["checks"][name], "passed")

    def test_row_count_is_bounded(self):
        run = subprocess.run(
            [sys.executable, str(ROOT / "scripts/verify_candidate.py"), "--rows", "5001"],
            cwd=ROOT, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(run.returncode, 2)
        self.assertIn("1 to 5000", run.stderr)

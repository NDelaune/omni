"""Synthetic storage posture checks; never enable or suspend disk encryption."""
import json
import subprocess
import unittest
from unittest.mock import Mock

from scripts.storage_readiness import check_drive


class StorageReadiness(unittest.TestCase):
    def fixture(self, status="FullyEncrypted", protection="On", percent=100, drive="C:"):
        return Mock(return_value=subprocess.CompletedProcess([], 0, stdout=json.dumps(
            {"drive":drive,"status":status,"protection":protection,"percent":percent}), stderr=""))

    def test_only_full_active_encryption_is_confirmed(self):
        self.assertEqual(check_drive("c:",os_name="nt",runner=self.fixture())["status"],"protected")
        for values in ({"protection":"Off"},{"status":"EncryptionPaused","percent":100},
                       {"status":"EncryptionInProgress","percent":75}):
            with self.subTest(values=values):
                self.assertEqual(check_drive("C:",os_name="nt",runner=self.fixture(**values))["status"],
                                 "not-confirmed-protected")

    def test_unknown_and_missing_permissions_never_confirm(self):
        for runner in (self.fixture(drive="D:"),self.fixture(status="Unknown"),
                       Mock(side_effect=subprocess.CalledProcessError(1,[])),
                       Mock(side_effect=subprocess.TimeoutExpired([],15))):
            self.assertEqual(check_drive("C:",os_name="nt",runner=runner)["status"],"unverified")
        runner=Mock()
        self.assertEqual(check_drive("C:",os_name="posix",runner=runner)["status"],"unverified")
        runner.assert_not_called()

    def test_rejects_paths_and_unapproved_commands(self):
        runner=Mock()
        for value in ("C:/temp","C:;other",""):
            with self.assertRaises(ValueError):
                check_drive(value,os_name="nt",runner=runner)
        runner.assert_not_called()

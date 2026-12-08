import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from scripts.package_release import REQUIRED, build, verify


class ReleasePackageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "repo"
        self.root.mkdir()
        self.out = Path(temp.name) / "out"
        self.out.mkdir()
        self.run_git("init", "-q")
        for name in REQUIRED | {"retained-inputs/actual-export.csv", "private.env", "tmp/user.db"}:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((f"Committed {name}\n").encode())
        self.run_git("add", "--", ".")
        self.run_git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                     "commit", "-qm", "Synthetic baseline")

    def run_git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], stderr=subprocess.STDOUT)

    def test_package_proves_commit_and_excludes_incidental_files(self):
        (self.root / "app.py").write_bytes(b"Dirty local edit\n")
        (self.root / "README.md").write_bytes(b"Untracked local content\n")
        archive, commit = build(self.root, "HEAD", "0.1.0-rc.1", self.out)
        report = verify(archive)
        self.assertEqual(report["source_commit"], commit)
        self.assertEqual(report["source_commit"], self.run_git("rev-parse", "HEAD").decode().strip())
        self.assertEqual(set(report["files"]), REQUIRED)
        self.assertEqual(report["status"], "release-candidate-not-approved")
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(z.read("omni-0.1.0-rc.1/app.py"), b"Committed app.py\n")

    def test_repeatable_archive_not_overwritten_and_corruption_rejected(self):
        archive, _ = build(self.root, "HEAD", "0.1.0", self.out)
        old = archive.read_bytes()
        alternate = self.out / "another"
        alternate.mkdir()
        another, _ = build(self.root, "HEAD", "0.1.0", alternate)
        self.assertEqual(old, another.read_bytes())
        with self.assertRaises(FileExistsError):
            build(self.root, "HEAD", "0.1.0", self.out)
        archive.write_bytes(old + b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify(archive)

    def test_archive_without_manifest_members_is_not_verified_by_checksum_alone(self):
        archive, _ = build(self.root, "HEAD", "0.1.0", self.out)
        with zipfile.ZipFile(archive, "a") as z:
            z.writestr("omni-0.1.0/unexpected.csv", "not in the manifest")
        checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.with_name(archive.name + ".sha256").write_text(
            f"{checksum}  {archive.name}\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "entries do not match"):
            verify(archive)

    def test_rejects_invalid_version_and_incomplete_commit(self):
        with self.assertRaises(ValueError):
            build(self.root, "HEAD", "../wrong", self.out)
        self.run_git("rm", "-q", "--", "app.py")
        self.run_git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                     "commit", "-qm", "Remove required source")
        with self.assertRaisesRegex(ValueError, "app.py"):
            build(self.root, "HEAD", "0.1.0", self.out)

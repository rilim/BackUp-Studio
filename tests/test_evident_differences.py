"""Evident differences are not hashed during the scan, yet every copy is verified."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import file_ops
from config import Settings


class EvidentDifferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = file_ops.io_path(self.temp.name)
        self.source, self.backup = self.root / "source", self.root / "backup"
        self.source.mkdir()
        self.backup.mkdir()
        self.settings = Settings(str(self.source), str(self.backup), exclusions=[], retries=1)

    def write(self, root, name, data):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def run_plan(self, plan, names, **options):
        return file_ops.execute(plan, set(names), self.settings, log_directory=self.root / "logs", **options)

    def test_scan_reads_only_files_with_equal_sizes(self):
        self.write(self.source, "new.txt", b"brand new")
        self.write(self.source, "grown.txt", b"longer content")
        self.write(self.backup, "grown.txt", b"short")
        self.write(self.backup, "old.txt", b"only in backup")
        self.write(self.source, "same.txt", b"abcd")
        self.write(self.backup, "same.txt", b"abcd")
        hashed = []
        original = file_ops.file_hash
        def spy(path, *args):
            hashed.append(path.name)
            return original(path, *args)
        with patch.object(file_ops, "file_hash", side_effect=spy):
            plan = file_ops.compare(self.settings)
        self.assertEqual(sorted(hashed), ["same.txt", "same.txt"])
        self.assertEqual((plan.verified_hashes, plan.skipped_hashes), (2, 4))
        statuses = {row.relative: row.status for row in plan.rows}
        self.assertEqual(statuses, {"new.txt": "source_only", "grown.txt": "modified",
                                    "old.txt": "destination_only", "same.txt": "identical"})

    def test_unhashed_copy_and_overwrite_are_verified_and_archived(self):
        self.write(self.source, "new.txt", b"brand new")
        self.write(self.source, "grown.txt", b"longer content")
        self.write(self.backup, "grown.txt", b"short")
        plan = file_ops.compare(self.settings)
        report = self.run_plan(plan, ["new.txt", "grown.txt"])
        self.assertEqual((report["completed"], report["failed"]), (2, 0))
        self.assertEqual((self.backup / "new.txt").read_bytes(), b"brand new")
        self.assertEqual((self.backup / "grown.txt").read_bytes(), b"longer content")
        archived = list((self.root / "backup.versions").glob("*/before_sync/grown.txt"))
        self.assertEqual([path.read_bytes() for path in archived], [b"short"])

    def test_overwrite_without_versions_relies_on_unchanged_identity(self):
        self.settings.keep_versions = False
        self.write(self.source, "grown.txt", b"longer content")
        self.write(self.backup, "grown.txt", b"short")
        report = self.run_plan(file_ops.compare(self.settings), ["grown.txt"])
        self.assertEqual(report["completed"], 1)
        self.assertEqual((self.backup / "grown.txt").read_bytes(), b"longer content")

    def test_source_changed_after_scan_is_not_copied(self):
        path = self.write(self.source, "new.txt", b"brand new")
        plan = file_ops.compare(self.settings)
        path.write_bytes(b"changed after the scan")
        # The preflight stops the whole operation before anything is written.
        with self.assertRaises(file_ops.StaleComparison):
            self.run_plan(plan, ["new.txt"])
        self.assertFalse((self.backup / "new.txt").exists())

    def test_failed_read_back_never_replaces_destination(self):
        self.write(self.source, "grown.txt", b"longer content")
        self.write(self.backup, "grown.txt", b"short")
        plan = file_ops.compare(self.settings)
        with patch.object(file_ops, "file_hash", return_value="0" * 64):
            report = self.run_plan(plan, ["grown.txt"])
        self.assertEqual(report["failed"], 1)
        self.assertIn("patikra nepavyko", report["items"][0]["message"])
        self.assertEqual((self.backup / "grown.txt").read_bytes(), b"short")
        self.assertFalse([p for p in self.backup.iterdir() if p.name.startswith(".backup-part-")])

    def test_cleanup_deletes_only_after_archiving_unhashed_file(self):
        self.write(self.backup, "gone/old.txt", b"precious")
        plan = file_ops.compare(self.settings, "cleanup")
        self.assertEqual(plan.skipped_hashes, 1)
        received = []
        original = file_ops.remove_archived_file
        def removal(path, expected, *args):
            received.append(expected.digest)
            return original(path, expected, *args)
        with patch.object(file_ops, "remove_archived_file", side_effect=removal):
            report = self.run_plan(plan, ["gone/old.txt", "gone"])
        self.assertEqual(report["failed"], 0)
        self.assertFalse((self.backup / "gone").exists())
        archived = next((self.root / "backup.versions").glob("*/deleted_from_backup/gone/old.txt"))
        self.assertEqual(archived.read_bytes(), b"precious")
        self.assertEqual(received, [file_ops.file_hash(archived)])

    def test_restore_overwrite_with_different_sizes(self):
        self.write(self.source, "doc.txt", b"damaged")
        self.write(self.backup, "doc.txt", b"good backup copy")
        plan = file_ops.compare(self.settings, "restore")
        report = self.run_plan(plan, ["doc.txt"], overwrite=True)
        self.assertEqual(report["completed"], 1)
        self.assertEqual((self.source / "doc.txt").read_bytes(), b"good backup copy")


if __name__ == "__main__":
    unittest.main()

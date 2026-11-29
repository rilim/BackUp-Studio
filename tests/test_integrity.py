"""Backup integrity check against the scan index (read-only for the backup)."""
from contextlib import closing
from pathlib import Path
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import file_ops
from config import Settings
from integrity import summary, verify_backup
from path_utils import resolve_root


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source, self.destination = self.root / "source", self.root / "backup"
        for folder in (self.source, self.destination):
            (folder / "docs").mkdir(parents=True)
            (folder / "docs" / "a.txt").write_bytes(b"alpha" * 100)
            (folder / "docs" / "b.txt").write_bytes(b"bravo" * 100)
            (folder / "c.bin").write_bytes(os.urandom(4096))
        (self.destination / "c.bin").write_bytes((self.source / "c.bin").read_bytes())
        self.cache = self.root / "state" / "hash_cache.sqlite3"
        self.logs = self.root / "state" / "logs"
        self.settings = Settings(str(self.source), str(self.destination), exclusions=[])

    def index(self):
        comparison = file_ops.compare(self.settings, cache_file=self.cache, use_cache=False)
        self.assertFalse(comparison.errors)
        return comparison

    def verify(self, **kwargs):
        return verify_backup(self.settings, self.cache, log_directory=self.logs, **kwargs)

    def stored_digest(self, relative):
        with closing(sqlite3.connect(self.cache)) as connection:
            row = connection.execute("SELECT digest FROM file_hashes WHERE root=? AND relative=?",
                                     (str(resolve_root(self.destination)), relative)).fetchone()
        return row[0] if row else None

    def test_intact_backup_is_fully_verified_and_logged(self):
        self.index()
        report = self.verify()
        self.assertEqual((report["verified"], report["failed"], report["corrupted"], report["missing"]), (3, 0, 0, 0))
        self.assertEqual(report["state"], "completed")
        self.assertEqual(report["bytes"], sum(p.stat().st_size for p in self.destination.rglob("*") if p.is_file()))
        logged = json.loads(next(self.logs.glob("*.json")).read_text(encoding="utf-8"))
        self.assertEqual((logged["mode"], logged["verified"]), ("verify", 3))
        self.assertIn("patikrinta 3", summary(report))

    def test_digest_mismatch_is_reported_and_index_entry_removed(self):
        self.index()
        with closing(sqlite3.connect(self.cache)) as connection, connection:
            connection.execute("UPDATE file_hashes SET digest=? WHERE root=? AND relative=?",
                               ("0" * 64, str(resolve_root(self.destination)), "docs/a.txt"))
        report = self.verify()
        self.assertEqual((report["corrupted"], report["verified"], report["state"]), (1, 2, "errors"))
        self.assertEqual(report["items"][0]["path"], "docs/a.txt")
        self.assertEqual(report["items"][0]["kind"], "corrupted")
        # The next scan must read the file again instead of trusting the bad digest.
        self.assertIsNone(self.stored_digest("docs/a.txt"))
        self.assertIsNotNone(self.stored_digest("docs/b.txt"))

    @unittest.skipUnless(os.name == "nt", "Windows keeps the creation time when contents are rewritten")
    def test_silent_corruption_is_detected_and_next_scan_shows_change(self):
        self.index()
        target = self.destination / "docs" / "a.txt"
        before = target.stat()
        target.write_bytes(b"ALPHA" * 100)  # Same size.
        os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
        report = self.verify()
        self.assertEqual(report["corrupted"], 1)
        rows = {row.relative: row for row in file_ops.compare(self.settings, cache_file=self.cache, use_cache=True).rows}
        self.assertEqual(rows["docs/a.txt"].status, "modified")

    def test_changed_unindexed_and_missing_files_are_separated(self):
        self.index()
        (self.destination / "docs" / "b.txt").write_bytes(b"changed in the usual way")
        (self.destination / "new.txt").write_bytes(b"never scanned")
        (self.destination / "c.bin").unlink()
        report = self.verify()
        self.assertEqual((report["verified"], report["changed"], report["unindexed"], report["missing"]), (1, 1, 1, 1))
        self.assertEqual([item["path"] for item in report["items"]], ["c.bin"])
        self.assertEqual(report["items"][0]["kind"], "missing")
        # Only the destination is read: the source may be gone.
        self.settings.source = str(self.root / "no-such-source")
        self.assertEqual(self.verify()["missing"], 1)

    def test_excluded_folders_are_neither_verified_nor_missing(self):
        self.index()
        self.settings.exclusions = ["docs"]
        report = self.verify()
        self.assertEqual((report["verified"], report["missing"]), (1, 0))

    def test_without_index_the_user_is_told_to_scan_first(self):
        with self.assertRaisesRegex(file_ops.BackupError, "Pilna patikra"):
            self.verify()

    def test_missing_backup_folder_is_an_error(self):
        self.index()
        self.settings.destination = str(self.root / "gone")
        with self.assertRaisesRegex(file_ops.BackupError, "aplanko nėra"):
            self.verify()

    def test_cancel_stops_without_report(self):
        self.index()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(file_ops.Cancelled):
            self.verify(cancel=cancel)
        self.assertFalse(self.logs.exists() and any(self.logs.glob("*.json")))

    def test_progress_reports_bytes(self):
        self.index()
        seen = []
        self.verify(notify=seen.append)
        final = [item for item in seen if item.get("phase") == "verify"][-1]
        self.assertEqual((final["done"], final["total"]), (3, 3))
        self.assertEqual(final["bytes"], final["total_bytes"])


if __name__ == "__main__":
    unittest.main()

"""Last successful backup per folder pair and the start-up reminder."""
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup_state
from config import Settings


class BackupStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / "state"
        self.source, self.destination = str(Path(self.temp.name) / "src"), str(Path(self.temp.name) / "dst")

    def test_record_and_read_back(self):
        when = datetime(2026, 11, 1, 12, 30)
        self.assertEqual(backup_state.record(self.state, self.source, self.destination, "backup", when), "")
        self.assertEqual(backup_state.last(self.state, self.source, self.destination), when)
        self.assertIsNone(backup_state.last(self.state, self.source, self.destination, "verify"))
        self.assertIsNone(backup_state.last(self.state, self.source, self.destination + "2"))

    def test_pair_key_ignores_trailing_separator_and_case_on_windows(self):
        key = backup_state.pair_key(self.source, self.destination)
        self.assertEqual(backup_state.pair_key(self.source + os.sep, self.destination), key)
        if os.name == "nt":
            self.assertEqual(backup_state.pair_key(self.source.upper(), self.destination), key)

    def test_history_is_used_when_no_state_was_recorded(self):
        logs = self.state / "logs"
        logs.mkdir(parents=True)
        for name, state, finished in (("20261101_x", "completed", "2026-11-01T10:00:00"),
                                      ("20261105_x", "errors", "2026-11-05T10:00:00")):
            (logs / f"{name}.json").write_text(json.dumps({
                "mode": "sync", "state": state, "source": self.source, "destination": self.destination,
                "started": finished, "finished": finished}), encoding="utf-8")
        (logs / "broken.json").write_text("{", encoding="utf-8")
        self.assertEqual(backup_state.last(self.state, self.source, self.destination), datetime(2026, 11, 1, 10))

    def test_stale_message(self):
        now = datetime(2026, 11, 29, 9)
        self.assertIn("dar nėra", backup_state.stale_message(self.state, self.source, self.destination, 7, now))
        self.assertEqual(backup_state.stale_message(self.state, self.source, self.destination, 0, now), "")
        self.assertEqual(backup_state.stale_message(self.state, "", self.destination, 7, now), "")
        backup_state.record(self.state, self.source, self.destination, "backup", now - timedelta(days=3))
        self.assertEqual(backup_state.stale_message(self.state, self.source, self.destination, 7, now), "")
        backup_state.record(self.state, self.source, self.destination, "backup", now - timedelta(days=23))
        message = backup_state.stale_message(self.state, self.source, self.destination, 7, now)
        self.assertIn("2026-11-06", message)
        self.assertIn("prieš 23 d.", message)

    def test_up_to_date_requires_a_clean_backup_scan_with_nothing_to_copy(self):
        def comparison(*statuses, mode="sync", errors=()):
            return SimpleNamespace(mode=mode, errors=list(errors), rows=[SimpleNamespace(status=s) for s in statuses])
        self.assertTrue(backup_state.up_to_date(comparison("identical", "destination_only")))
        self.assertFalse(backup_state.up_to_date(comparison("identical", "modified")))
        self.assertFalse(backup_state.up_to_date(comparison("source_only")))
        self.assertFalse(backup_state.up_to_date(comparison("identical", errors=["x"])))
        self.assertFalse(backup_state.up_to_date(comparison("identical", mode="restore")))
        self.assertFalse(backup_state.up_to_date(None))

    def test_unwritable_state_is_reported_not_raised(self):
        self.state.parent.mkdir(exist_ok=True)
        self.state.write_text("a file, not a folder", encoding="utf-8")
        self.assertIn("Nepavyko", backup_state.record(self.state, self.source, self.destination, "backup"))

    def test_setting_is_validated(self):
        self.assertEqual(Settings().stale_days, 7)
        for bad in (-1, 366, "7", 1.5):
            with self.assertRaises(ValueError):
                Settings(stale_days=bad).validate()


if __name__ == "__main__":
    unittest.main()

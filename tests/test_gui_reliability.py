"""GUI: backup integrity button, stale-backup reminder and per-monitor DPI changes."""
from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import tkinter as tk
    import ui
    import ui_theme
    from ui import BackupApp
except ImportError:
    tk = None
import backup_state
import dpi
from main import create_demo


@unittest.skipIf(tk is None, "tkinter unavailable")
class GuiReliabilityTests(unittest.TestCase):
    def setUp(self):
        try:
            self.window = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No GUI display: {error}")
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.callback_errors = []
        self.window.report_callback_exception = lambda kind, error, trace: self.callback_errors.append(str(error))
        self.patches = [patch("ui.messagebox.showerror"), patch("ui.messagebox.showinfo"),
                        patch("ui.messagebox.showwarning"), patch("ui.messagebox.askyesno", return_value=True)]
        self.mocks = [item.start() for item in self.patches]
        self.settings = create_demo(self.root)
        self.original_scaling = float(self.window.tk.call("tk", "scaling"))
        self.app = None

    def tearDown(self):
        if self.app is not None:
            if self.app.busy:
                self.app.cancel_work()
                self.drain()
            for after in (self.app.poll_id, self.app.density_id):
                if after is not None:
                    self.window.after_cancel(after)
        self.window.destroy()
        for item in self.patches:
            item.stop()
        ui_theme.SCALE = 1.0
        self.temporary.cleanup()
        self.assertEqual(self.callback_errors, [])

    def start(self, demo=True):
        self.app = BackupApp(self.window, self.settings, data_directory=self.root / "state", demo=demo)
        self.window.update()
        return self.app

    def drain(self):
        deadline = time.monotonic() + 15
        while self.app.busy and time.monotonic() < deadline:
            self.window.update()
            time.sleep(.01)
        self.window.update()
        self.assertFalse(self.app.busy, "Background operation did not finish")

    def toplevels(self):
        return [w for w in self.window.winfo_children() if isinstance(w, tk.Toplevel)]

    def test_verify_button_checks_backup_and_records_history(self):
        app = self.start()
        self.assertEqual(app.verify_button.cget("text"), ui.T("Tikrinti kopijos vientisumą"))
        app.start_scan(full=True)
        self.drain()
        app.start_verify()
        self.assertEqual(app.cancel_button.cget("text"), ui.T("Nutraukti tikrinimą"))
        self.drain()
        self.assertIn("Kopijos patikra: patikrinta", app.status_var.get())
        self.assertEqual(self.toplevels(), [])  # Nothing wrong: no problem window.
        self.assertIsNotNone(backup_state.last(self.root / "state", self.settings.source,
                                               self.settings.destination, "verify"))
        app.show_page("history")
        modes = [app.history_tree.item(item, "values")[1] for item in app.history_tree.get_children()]
        self.assertIn(ui.T("Kopijos patikra"), modes)
        first = app.history_tree.get_children()[0]
        app.history_tree.selection_set(first)
        self.window.update()
        self.assertIn("Kopijos patikra", app.history_detail.get("1.0", "end"))

    def test_verify_without_index_shows_error(self):
        app = self.start()
        app.start_verify()
        self.drain()
        self.mocks[0].assert_called_once()
        self.assertIn("Pilna patikra", self.mocks[0].call_args[0][1])

    def test_verify_button_only_on_backup_page(self):
        app = self.start()
        app.show_page("restore")
        self.assertFalse(app.verify_button.winfo_exists())

    def test_stale_reminder_on_start_up(self):
        backup_state.record(self.root / "state", self.settings.source, self.settings.destination, "backup",
                            datetime.now() - timedelta(days=30))
        app = self.start(demo=False)
        self.assertIn(ui.T("Paskutinė sėkminga kopija: "), app.status_var.get())
        self.assertEqual(str(app.status_label.cget("fg")), ui_theme.AMBER)

    def test_no_reminder_for_recent_backup_or_disabled_setting(self):
        backup_state.record(self.root / "state", self.settings.source, self.settings.destination, "backup")
        app = self.start(demo=False)
        self.assertNotIn(ui.T("Paskutinė sėkminga kopija: "), app.status_var.get())

    def test_clean_scan_with_nothing_to_copy_records_backup(self):
        app = self.start()
        app.start_scan()
        self.drain()
        app.selected = {row.relative for row in app.comparison.rows if row.status in ("source_only", "modified")}
        app.start_execute()
        self.drain()  # Execution, then the automatic follow-up scan.
        self.drain()
        self.assertIsNotNone(backup_state.last(self.root / "state", self.settings.source, self.settings.destination))

    def test_dpi_change_rebuilds_at_new_scale_and_keeps_comparison(self):
        app = self.start()
        app.start_scan()
        self.drain()
        rows = len(app.comparison.rows)
        status = app.status_var.get()
        old_dpi = app.dpi
        with patch.object(dpi, "per_monitor", return_value=True), \
                patch.object(dpi, "window_dpi", return_value=old_dpi * 3 // 2):
            app.check_dpi()
            self.window.update()
        self.assertEqual(app.dpi, old_dpi * 3 // 2)
        self.assertAlmostEqual(float(self.window.tk.call("tk", "scaling")), app.dpi / 72.0, places=3)
        self.assertAlmostEqual(ui_theme.SCALE, app.dpi / 96.0, places=2)
        self.assertEqual(app.row_height, ui_theme.S(38))
        self.assertEqual(int(tk.ttk.Style(self.window).lookup("Treeview", "rowheight")), ui_theme.S(38))
        self.assertEqual(len(app.comparison.rows), rows)
        self.assertEqual(app.status_var.get(), status)
        self.assertTrue(app.tree.winfo_exists())
        with patch.object(dpi, "per_monitor", return_value=True), patch.object(dpi, "window_dpi", return_value=old_dpi):
            app.check_dpi()
            self.window.update()
        self.assertEqual(app.dpi, old_dpi)
        self.window.tk.call("tk", "scaling", self.original_scaling)

    def test_dpi_change_waits_for_running_work_and_dialogs(self):
        app = self.start()
        app.busy = True
        with patch.object(dpi, "per_monitor", return_value=True), patch.object(dpi, "window_dpi", return_value=192):
            app.check_dpi()
            self.assertTrue(app.dpi_pending)
            self.assertNotEqual(app.dpi, 192)
            app.busy = False
            app.open_exclusions()
            app.check_dpi()
            self.assertTrue(app.dpi_pending)
            app.exclusion_window.destroy()
            app.check_dpi()
        self.assertEqual(app.dpi, 192)
        self.assertFalse(app.dpi_pending)
        self.window.tk.call("tk", "scaling", self.original_scaling)

    def test_system_aware_process_ignores_monitor_dpi(self):
        app = self.start()
        with patch.object(dpi, "per_monitor", return_value=False), patch.object(dpi, "window_dpi", return_value=192):
            app.check_dpi()
        self.assertNotEqual(app.dpi, 192)


class DpiHelperTests(unittest.TestCase):
    def test_window_dpi_handles_bad_widgets(self):
        self.assertIsNone(dpi.window_dpi(object()))

    def test_awareness_level_is_reported(self):
        self.assertIn(dpi.current_awareness(), ("unaware", "system", "per_monitor"))


if __name__ == "__main__":
    unittest.main()

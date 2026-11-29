"""Activity history page (BackupApp part)."""
from integrity import summary as verify_summary
from pathlib import Path
import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from path_utils import display_text, display_data
from utils import HISTORY_LABELS
from ui_theme import FONT, T, label, button, card
import ui_theme as th


class HistoryPageMixin:
    def build_history(self):
        self.history_reports = {}
        panel = card(self.content)
        panel.pack(fill="both", expand=True)
        toolbar = tk.Frame(panel, bg=th.WHITE)
        toolbar.pack(fill="x", padx=16, pady=14)
        label(toolbar, "OPERACIJŲ ŽURNALAS", size=9, color=th.MUTED, bold=True).pack(side="left")
        button(toolbar, "Atnaujinti", lambda: self.show_page("history")).pack(side="right")
        self.history_tree = ttk.Treeview(panel, columns=("date", "mode", "success", "errors", "state"), show="headings", height=7)
        for key, title, width in [("date", "LAIKAS", 170), ("mode", "VEIKSMAS", 180), ("success", "ATLIKTA", 90),
                                  ("errors", "KLAIDOS", 90), ("state", "REZULTATAS", 140)]:
            self.history_tree.heading(key, text=T(title), anchor="w")
            self.history_tree.column(key, width=width, anchor="w")
        self.history_tree.pack(fill="x", padx=16)
        self.history_tree.bind("<<TreeviewSelect>>", self.show_history_details)
        logs = self.data_directory / "logs"
        warnings = []
        for file in sorted(logs.glob("*.json"), reverse=True):
            try:
                report = json.loads(file.read_text(encoding="utf-8"))
                item = self.history_tree.insert("", "end", values=(report["started"].replace("T", " "),
                    T(HISTORY_LABELS.get(report["mode"], report["mode"])), report["completed"], report["failed"],
                    T({"completed": "Baigta", "completed_with_skips": "Baigta su praleidimais", "errors": "Yra klaidų", "cancelled": "Sustabdyta", "running": "Nebaigta / vykdoma"}.get(report["state"], report["state"]))))
                self.history_reports[item] = (report, file)
            except (OSError, ValueError, KeyError, TypeError) as error:
                warnings.append(f"{file.name}: {error}")
        self.history_detail = tk.Text(panel, font=(FONT, 10), bg=th.DETAIL_BG, fg=th.INK, insertbackground=th.INK,
                                      wrap="word", relief="flat", bd=0, padx=14, pady=14)
        self.history_detail.pack(fill="both", expand=True, padx=16, pady=16)
        empty_text = "Pasirinkite operaciją, kad pamatytumėte failus, rezultatą ir versijų aplanką." if self.history_reports else "Čia matysite atliktus kopijavimus, atkūrimus ir valymus.\n\nPirmiausia darbo lange patikrinkite skirtumus ir atlikite pasirinktus veiksmus."
        if warnings:
            empty_text += "\n\nNeperskaityti žurnalai:\n" + "\n".join(warnings)
        self.history_detail.insert("1.0", T(empty_text))
        self.history_detail.configure(state="disabled")
        controls = tk.Frame(self.content, bg=th.BG)
        # Reserve the button row first: on scaled displays the detail text would otherwise push it out of view.
        controls.pack(side="bottom", fill="x", pady=(16, 0), before=panel)
        button(controls, "Atverti operacijos versijas", self.open_history_archive, primary=True).pack(side="left")
        button(controls, "Tvarkyti versijas…", lambda: self.open_prune()).pack(side="left", padx=(10, 0))
        button(controls, "Eksportuoti žurnalą", self.export_history).pack(side="left", padx=10)
        button(controls, "Žurnalų aplankas", lambda: self.open_path(logs)).pack(side="left")

    def history_selection(self):
        selection = self.history_tree.selection()
        return self.history_reports.get(selection[0]) if selection else None

    def show_history_details(self, event=None):
        selected = self.history_selection()
        if not selected:
            return
        report, file = selected
        if report.get("mode") == "prune":
            content = [f"{T('Versijų aplankas: ')}{report.get('archive', '')}", ""]
        elif report.get("mode") == "verify":
            content = [f"{T('Kopija: ')}{report['destination']}", T(verify_summary(report)), ""]
        else:
            content = [f"{T('Šaltinis: ')}{report['source']}", f"{T('Kopija: ')}{report['destination']}",
                       f"{T('Versijų aplankas: ')}{report.get('archive') or T('Šiai operacijai versijų nebuvo')}", ""]
        content += [T(f"Atlikta: {report['completed']} | Klaidų: {report['failed']} | Praleista: {report['skipped']} | Sustabdyta: {report['cancelled']}"), ""]
        states = {"completed": "ATLIKTA", "failed": "KLAIDA", "skipped": "PRALEISTA", "cancelled": "SUSTABDYTA"}
        for item in report.get("items", []):
            content.append(f"{T(states.get(item['status'], item['status']))}  {item['path']}" + (f"\n    {T(item['message'])}" if item.get("message") else ""))
        if report.get("scan_skipped"):
            content.extend(["", T(f"Dėl skaitymo klaidų: {report['scan_skipped']}")])
            for item in report.get("scan_skipped_items", []):
                content.append(f"{T('Skaitymo klaida – praleisti')}  {item['path']}\n    {T(item['message'])}")
        self.history_detail.configure(state="normal")
        self.history_detail.delete("1.0", "end")
        self.history_detail.insert("1.0", display_text("\n".join(content)))
        self.history_detail.configure(state="disabled")

    def open_history_archive(self):
        selected = self.history_selection()
        if not selected:
            messagebox.showinfo(T("Pasirinkite operaciją"), T("Pažymėkite operaciją istorijos lentelėje."), parent=self.root)
        elif selected[0].get("archive"):
            self.open_path(selected[0]["archive"])
        else:
            messagebox.showinfo(T("Versijų nėra"), T("Šioje operacijoje nebuvo archyvuotų arba perrašytų failų su versijų išsaugojimu."), parent=self.root)

    def export_history(self):
        selected = self.history_selection()
        if not selected:
            messagebox.showinfo(T("Pasirinkite operaciją"), T("Pažymėkite operaciją istorijos lentelėje."), parent=self.root)
            return
        report, original = selected
        path = filedialog.asksaveasfilename(parent=self.root, title=T("Eksportuoti operacijos žurnalą"), defaultextension=".json",
                                           filetypes=[(T("JSON žurnalas"), "*.json")], initialfile=original.name)
        if path:
            try:
                Path(path).write_text(json.dumps(display_data(report), ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as error:
                messagebox.showerror(T("Eksportas nepavyko"), T(str(error)), parent=self.root)

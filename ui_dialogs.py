"""Exclusions editor and old-version cleanup dialogs."""
from pathlib import Path
import os
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, ttk
from path_utils import display_path
from file_ops import Cancelled, SYSTEM_EXCLUSIONS
from retention import CONTENT_LABELS, find_unique_files, list_archive_runs, plan_for_settings, prune
from utils import HISTORY_LABELS, normalize_exclusion
from ui_theme import FONT, S, T, fit_window, format_size, PathTextVar, label, button, card
import ui_theme as th


class ExclusionsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title(T("Nekopijuojami aplankai"))
        fit_window(self, 820, 640, 720, 570)
        self.configure(bg=th.BG)
        self.transient(app.root)
        self.grab_set()
        self.values = list(app.settings.exclusions)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        title = tk.Frame(self, bg=th.BG)
        title.grid(row=0, column=0, sticky="ew", padx=26, pady=(24, 14))
        label(title, "Ką norite praleisti?", size=20, bold=True).pack(anchor="w")
        label(title, "Šie aplankai ir visas jų turinys bus praleisti abiejose pusėse.", color=th.MUTED).pack(anchor="w", pady=(7, 0))
        note = label(self, "Išimtys galioja palyginimui, kopijavimui, atkūrimui ir valymui.", color=th.TEAL, bg=th.TEAL_LIGHT,
                     anchor="w", padx=15, pady=12)
        note.grid(row=1, column=0, sticky="ew", padx=26, pady=(0, 12))
        panel = card(self)
        panel.grid(row=2, column=0, sticky="nsew", padx=26)
        label(panel, "APLANKAI ŠALTINIO VIDUJE", size=9, color=th.MUTED, bold=True).pack(anchor="w", padx=14, pady=12)
        search = tk.Frame(panel, bg=th.WHITE)
        search.pack(fill="x", padx=14, pady=(0, 10))
        label(search, "Ieškoti išimčių").pack(side="left", padx=(0, 10))
        self.search_value = tk.StringVar()
        ttk.Entry(search, textvariable=self.search_value).pack(side="left", fill="x", expand=True)
        listing = tk.Frame(panel, bg=th.WHITE)
        listing.pack(fill="both", expand=True, padx=14)
        listing.rowconfigure(0, weight=1)
        listing.columnconfigure(0, weight=1)
        self.listbox = tk.Listbox(listing, font=(FONT, 11), bg=th.WHITE, fg=th.INK, bd=0, highlightthickness=0,
                                  selectbackground=th.TEAL_LIGHT, selectforeground=th.TEAL, activestyle="none", selectmode="extended")
        self.listbox.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(listing, orient="vertical", command=self.listbox.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(listing, orient="horizontal", command=self.listbox.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.listbox.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.count_label = label(panel, size=9, color=th.MUTED, anchor="w")
        self.count_label.pack(fill="x", padx=14, pady=8)
        if os.name == "nt":
            label(panel, T("Automatiškai praleidžiama: ") + ", ".join(SYSTEM_EXCLUSIONS),
                  size=9, color=th.MUTED, anchor="w").pack(fill="x", padx=14, pady=(0, 8))
        self.search_value.trace_add("write", lambda *args: self.refresh())
        self.listbox.bind("<<ListboxSelect>>", lambda event: self.update_count())
        self.refresh()
        editor = tk.Frame(self, bg=th.BG)
        editor.grid(row=3, column=0, sticky="ew", padx=26, pady=12)
        self.entry_value = PathTextVar()
        entry = ttk.Entry(editor, textvariable=self.entry_value, font=(FONT, 10))
        entry.pack(side="left", fill="x", expand=True, ipady=7)
        entry.bind("<Return>", lambda event: self.add_typed())
        button(editor, "Pridėti kelią", self.add_typed).pack(side="left", padx=(8, 0))
        tools = tk.Frame(self, bg=th.BG)
        tools.grid(row=4, column=0, sticky="ew", padx=26)
        button(tools, "+ Pasirinkti aplanką…", self.browse).pack(side="left")
        button(tools, "Pašalinti pažymėtus", self.remove).pack(side="left", padx=8)
        label(self, "Pavyzdys: Dokumentai/Laikina. Galima įklijuoti ir pilną šaltinio poaplankio kelią.",
              size=9, color=th.MUTED, anchor="w").grid(row=5, column=0, sticky="ew", padx=26, pady=(10, 4))
        footer = tk.Frame(self, bg=th.BG)
        footer.grid(row=6, column=0, sticky="ew", padx=26, pady=(10, 24))
        button(footer, "Taikyti išimtis", self.apply, primary=True).pack(side="right")
        button(footer, "Atšaukti", self.destroy).pack(side="right", padx=8)
        self.bind("<Escape>", lambda event: self.destroy())

    def refresh(self):
        selected = {self.visible_values[i] for i in self.listbox.curselection()}
        query = self.search_value.get().casefold()
        self.visible_values = [item for item in self.values if query in item.casefold()]
        self.listbox.delete(0, "end")
        for index, item in enumerate(self.visible_values):
            self.listbox.insert("end", display_path(item))
            if item in selected:
                self.listbox.selection_set(index)
        self.update_count()

    def update_count(self):
        self.count_label.configure(text=T(f"Išimčių: {len(self.values)}  ·  Rodoma: {len(self.visible_values)}"
                                         f"  ·  Pažymėta: {len(self.listbox.curselection())}"))

    def add(self, text):
        try:
            item = normalize_exclusion(text, self.app.source_var.get())
            if item not in self.values:
                self.values.append(item)
                self.values.sort(key=str.casefold)
                self.refresh()
            self.entry_value.set("")
        except ValueError as error:
            messagebox.showerror(T("Netinkama išimtis"), T(str(error)), parent=self)

    def add_typed(self):
        self.add(self.entry_value.get())

    def browse(self):
        root = Path(self.app.source_var.get()).expanduser()
        if not root.is_dir():
            messagebox.showinfo(T("Pasirinkite šaltinį"), T("Pirmiausia pagrindiniame lange pasirinkite esantį šaltinio aplanką.\nKelio išimtį taip pat galite įvesti ranka."), parent=self)
            return
        chosen = filedialog.askdirectory(title=T("Pasirinkite nekopijuojamą šaltinio poaplankį"), initialdir=root, parent=self)
        if chosen:
            self.add(chosen)

    def remove(self):
        selected = {self.visible_values[index] for index in self.listbox.curselection()}
        self.values = [item for item in self.values if item not in selected]
        self.refresh()

    def apply(self):
        self.app.settings.exclusions = self.values
        self.app.invalidate("Išimtys pakeistos. Patikrinkite skirtumus iš naujo.")
        self.app.persist_settings()
        self.app.refresh_exclusion_label()
        self.destroy()


class PruneDialog(tk.Toplevel):
    """Review and delete old version-archive runs. Nothing is removed without a click."""
    MAX_LISTED_FILES = 2000

    def __init__(self, app, root_path, prompt=False):
        super().__init__(app.root)
        self.app = app
        self.archive = root_path
        self.settings = app.current_settings()
        self.prompt = prompt
        self.plan = []
        self.items = {}
        self.warnings = []
        self.unique = None  # run id -> [(relative, size)] once checked; None while unknown
        self.found = {}  # (run id, relative) -> where an identical copy was found
        self.checking = False
        self.selected_run = None
        self.auto_selected = None  # Row chosen by the dialog itself; a user's own choice is never overridden.
        self.result_text = ""  # Outcome of the last deletion, kept visible while the list refreshes.
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker = None
        self.close_requested = False
        self.withdraw()
        self.title(T("Senų versijų valymas"))
        fit_window(self, 1240, 980, 860, 600)
        self.configure(bg=th.BG)
        self.transient(app.root)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.rowconfigure(3, weight=1)
        header = tk.Frame(self, bg=th.BG)
        header.grid(row=0, column=0, sticky="ew", padx=26, pady=(20, 8))
        self.heading = label(header, "Versijų archyvas viršija nustatytas ribas" if prompt else "Senų versijų valymas",
                             size=19, bold=True)
        self.heading.pack(anchor="w")
        label(header, T("Archyvas: ") + display_path(root_path), color=th.MUTED, anchor="w",
              justify="left", wraplength=1100).pack(anchor="w", pady=(6, 0))
        label(header, self.rules_text(), color=th.MUTED, anchor="w").pack(anchor="w", pady=(2, 0))
        note = label(self, "Trinamos tik visos operacijos, kurias sukūrė ši programa. Naujausia ir nebaigtos operacijos "
                     "niekada netrinamos. Kiti archyvo aplankai neliečiami. Pažymėkite operaciją, kad pamatytumėte jos turinį.",
                     color=th.TEAL, bg=th.TEAL_LIGHT, anchor="w", justify="left", padx=15, pady=9, wraplength=1100)
        note.grid(row=1, column=0, sticky="ew", padx=26, pady=(0, 8))

        panel = card(self)
        panel.grid(row=2, column=0, sticky="nsew", padx=26)
        panel.rowconfigure(0, weight=1)
        panel.columnconfigure(0, weight=1)
        columns = (("date", "PRADĖTA", S(140)), ("mode", "VEIKSMAS", S(160)), ("folder", "APLANKAS", S(230)),
                   ("files", "FAILŲ", S(70)), ("size", "DYDIS", S(90)), ("plan", "PLANAS", S(380)))
        self.tree = ttk.Treeview(panel, columns=[key for key, _, _ in columns], show="headings", selectmode="browse")
        for key, title, width in columns:
            self.tree.heading(key, text=T(title), anchor="w")
            self.tree.column(key, width=width, anchor="e" if key in ("files", "size") else "w",
                             stretch=key == "plan")
        self.tree.tag_configure("delete", foreground=th.RED)
        self.tree.tag_configure("protected", foreground=th.MUTED)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<<TreeviewSelect>>", lambda event: self.show_selected())

        details = card(self)
        details.grid(row=3, column=0, sticky="nsew", padx=26, pady=(8, 0))
        details.rowconfigure(2, weight=1)
        details.columnconfigure(0, weight=1)
        title_row = tk.Frame(details, bg=th.WHITE)
        title_row.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(10, 0))
        self.detail_title = label(title_row, "OPERACIJOS TURINYS", size=9, color=th.MUTED, bold=True, anchor="w")
        self.detail_title.pack(side="left")
        self.open_button = button(title_row, "Atverti aplanką", self.open_selected)
        self.open_button.configure(pady=4, padx=8, font=(FONT, 9), state="disabled")
        self.open_button.pack(side="right")
        self.detail_info = label(details, "Pažymėkite operaciją viršutinėje lentelėje.", size=9, color=th.MUTED,
                                 anchor="w", justify="left", wraplength=1100)
        self.detail_info.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(4, 6))
        self.files = ttk.Treeview(details, columns=("path", "size", "where"), show="headings", selectmode="browse")
        for key, title, width in (("path", "FAILAS", S(520)), ("size", "DYDIS", S(90)), ("where", "KUR DAR YRA?", S(420))):
            self.files.heading(key, text=T(title), anchor="w")
            # Fixed widths (widened to the longest path) + a horizontal scrollbar: long paths are never cut off.
            self.files.column(key, width=width, minwidth=S(60), anchor="e" if key == "size" else "w", stretch=False)
        self.files.tag_configure("unique", foreground=th.RED)
        self.files.tag_configure("elsewhere", foreground=th.MUTED)
        self.files.grid(row=2, column=0, sticky="nsew", padx=(14, 0))
        file_scroll = ttk.Scrollbar(details, orient="vertical", command=self.files.yview)
        file_scroll.grid(row=2, column=1, sticky="ns", padx=(0, 14))
        file_xscroll = ttk.Scrollbar(details, orient="horizontal", command=self.files.xview)
        file_xscroll.grid(row=3, column=0, sticky="ew", padx=(14, 0))
        self.files.configure(yscrollcommand=file_scroll.set, xscrollcommand=file_xscroll.set)
        self.files.bind("<<TreeviewSelect>>", lambda event: self.show_file_detail())
        self.file_rows = {}
        self.file_detail = label(details, "Pažymėkite failą, kad pamatytumėte visą jo kelią.", size=9, color=th.MUTED,
                                 anchor="w", justify="left", wraplength=S(1100))
        self.file_detail.grid(row=4, column=0, columnspan=2, sticky="ew", padx=14, pady=(6, 10))

        self.summary = label(self, "Skaičiuojamas archyvo dydis…", bold=True, anchor="w")
        self.summary.grid(row=4, column=0, sticky="ew", padx=26, pady=(10, 0))
        self.warning = label(self, "", color=th.AMBER, anchor="w", justify="left", wraplength=1100)
        self.warning.grid(row=5, column=0, sticky="ew", padx=26, pady=(4, 0))
        footer = tk.Frame(self, bg=th.BG)
        footer.grid(row=6, column=0, sticky="ew", padx=26, pady=(10, 20))
        self.status = label(footer, "", size=9, color=th.MUTED, anchor="w")
        self.status.pack(side="left", fill="x", expand=True)
        self.delete_button = button(footer, "Ištrinti", self.confirm_delete, primary=True, danger=True)
        self.delete_button.configure(state="disabled")
        self.delete_button.pack(side="right")
        self.close_button = button(footer, "Ne dabar" if prompt else "Uždaryti", self.request_close)
        self.close_button.pack(side="right", padx=8)
        self.protocol("WM_DELETE_WINDOW", self.request_close)
        self.bind("<Escape>", lambda event: self.request_close())
        if not prompt:
            self.reveal()
        self.start_listing()
        self.poll_id = self.after(100, self.poll)

    def rules_text(self):
        parts = []
        if self.settings.keep_runs:
            parts.append(T("visada paliekamos paskutinės ") + str(self.settings.keep_runs))
        if self.settings.keep_days:
            parts.append(T("ne senesnės nei ") + f"{self.settings.keep_days} " + T("d."))
        if self.settings.max_versions_gb:
            parts.append(T("iki ") + f"{self.settings.max_versions_gb} GB")
        if not parts:
            return T("Taisyklės nenustatytos – nieko nesiūloma trinti. Nustatykite jas skiltyje „Nustatymai“.")
        return T("Taisyklės: ") + " · ".join(parts)

    def reveal(self):
        self.prompt = False
        self.deiconify()
        self.lift()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_set()

    def set_status(self, text=""):
        self.status.configure(text="  ·  ".join(part for part in (self.result_text, text) if part))

    def doomed(self):
        return [item for item in self.plan if item.action == "delete"]

    def start_listing(self):
        self.delete_button.configure(state="disabled")
        self.summary.configure(text=T("Skaičiuojamas archyvo dydis…"), fg=th.INK)
        self.unique = None
        self.cancel_event = threading.Event()
        cancel = self.cancel_event
        settings = self.settings

        def job():
            try:
                runs, warnings = list_archive_runs(self.archive, cancel)
                plan = plan_for_settings(settings, runs)
                self.events.put(("plan", (plan, warnings)))
                cleanup_runs = [item.run for item in plan if item.action == "delete" and item.run.mode == "cleanup"]
                if cleanup_runs:
                    roots = [value for value in (settings.source, settings.destination) if value.strip()]
                    try:
                        found = {}
                        result = find_unique_files(cleanup_runs, roots, cancel,
                                                   lambda done, total: self.events.put(("progress", (done, total))), found)
                        self.events.put(("unique", (result, found)))
                    except Cancelled:
                        raise
                    except Exception as error:
                        self.events.put(("unique_failed", str(error)))
            except Cancelled:
                self.events.put(("cancelled", None))
            except Exception as error:
                self.events.put(("error", str(error)))
        self.worker = threading.Thread(target=job, name="archive-inspection", daemon=True)
        self.worker.start()

    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def poll(self):
        progress = None
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "plan":
                if not self.show_plan(*value):
                    return
            elif kind == "progress":
                progress = value
            elif kind == "unique":
                self.show_unique(*value)
            elif kind == "unique_failed":
                self.checking = False
                self.unique = None
                self.set_status(T("Nepavyko patikrinti, ar failai yra kitur: ") + T(value))
                self.update_warning()
                self.update_delete_button()
            elif kind == "pruned":
                self.show_result(value)
            elif kind == "error":
                if self.prompt:
                    self.destroy_dialog()
                    return
                self.summary.configure(text=T("Archyvo patikrinti nepavyko."), fg=th.RED)
                self.set_status(T(value))
            elif kind == "cancelled":
                self.set_status(T("Veiksmas sustabdytas."))
        if progress and self.checking:
            self.set_status(T("Tikrinama, ar valymo archyvų failai yra kitur… ") + f"{progress[0]}/{progress[1]}")
        if self.close_requested and not self.busy():
            self.destroy_dialog()
            return
        self.poll_id = self.after(100, self.poll)

    def plan_text(self, item):
        if item.action == "keep":
            return T("Liks")
        if item.action == "protected":
            return T("Saugoma") + " – " + T(item.reason)
        text = T("Bus ištrinta") + " – " + T(item.reason)
        unique = (self.unique or {}).get(item.run.id)
        if unique:
            text += T(f"  ·  tik archyve: {len(unique)}")
        return text

    def show_plan(self, plan, warnings):
        """Returns False when the (hidden) prompt closed itself because nothing needs cleaning."""
        self.plan = plan
        doomed = self.doomed()
        if self.prompt:
            if not doomed:
                self.destroy_dialog()
                return False
            self.reveal()
        self.checking = any(item.run.mode == "cleanup" for item in doomed)
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        first_doomed = None
        for item in plan:
            run = item.run
            row = self.tree.insert("", "end", tags=(item.action,), values=(
                run.started.strftime("%Y-%m-%d %H:%M"), T(HISTORY_LABELS.get(run.mode, run.mode)), run.id,
                run.files, format_size(run.size), self.plan_text(item)))
            self.items[row] = item
            if item.action == "delete" and first_doomed is None:
                first_doomed = row
        total = sum(item.run.size for item in plan)
        freed = sum(item.run.size for item in doomed)
        files = sum(item.run.files for item in doomed)
        if not plan:
            self.summary.configure(text=T("Versijų archyve operacijų nėra."), fg=th.INK)
        elif doomed:
            self.summary.configure(fg=th.RED, text=T(f"Bus ištrinta operacijų: {len(doomed)} · failų: {files} · ")
                                   + format_size(freed) + T("  (archyve iš viso: ") + format_size(total) + ")")
        else:
            self.summary.configure(fg=th.TEAL, text=T(f"Archyvas atitinka taisykles. Operacijų: {len(plan)} · ")
                                   + format_size(total))
        self.warnings = warnings
        self.set_status(T("Tikrinama, ar valymo archyvų failai yra kitur…") if self.checking else
                        T(f"Nepažįstami elementai palikti: {len(warnings)}") if warnings else "")
        self.update_warning()
        self.update_delete_button()
        target = first_doomed or (self.tree.get_children()[0] if self.tree.get_children() else None)
        if target:
            self.select_row(target)
        return True

    def select_row(self, row):
        self.auto_selected = row
        self.tree.selection_set(row)
        self.tree.see(row)
        self.show_selected()

    def show_unique(self, result, found=None):
        self.unique = result
        self.found = found or {}
        self.checking = False
        self.set_status(T(f"Nepažįstami elementai palikti: {len(self.warnings)}") if self.warnings else "")
        for row, item in self.items.items():
            self.tree.set(row, "plan", self.plan_text(item))
        self.update_warning()
        self.update_delete_button()
        riskiest = max(self.items, key=lambda row: len(result.get(self.items[row].run.id, [])), default=None)
        selection = self.tree.selection()
        if (riskiest and result.get(self.items[riskiest].run.id)
                and (not selection or selection[0] == self.auto_selected)):
            self.select_row(riskiest)  # Show the run whose deletion would lose the most files.
        else:
            self.show_selected()

    def update_warning(self):
        cleanup_runs = [item.run for item in self.doomed() if item.run.mode == "cleanup"]
        if not cleanup_runs:
            self.warning.configure(text="")
        elif self.checking:
            self.warning.configure(fg=th.AMBER, text=T(f"⚠ Kopijos valymo archyvų tarp trinamų: {len(cleanup_runs)}. ")
                                   + T("Tikrinama, ar jų failai dar yra šaltinyje arba kopijoje…"))
        elif self.unique is None:
            self.warning.configure(fg=th.AMBER, text=T(f"⚠ Kopijos valymo archyvų tarp trinamų: {len(cleanup_runs)}. ")
                                   + T("Šie failai jau pašalinti iš šaltinio ir kopijos – archyvas yra paskutinė jų kopija."))
        else:
            unique = [entry for run in cleanup_runs for entry in self.unique.get(run.id, [])]
            if unique:
                self.warning.configure(fg=th.RED, text=T(f"⚠ Failų, kurių daugiau niekur nėra: {len(unique)} (")
                                       + format_size(sum(size for _, size in unique))
                                       + T("). Ištrynus šias operacijas jie bus prarasti. Pažymėkite operaciją, kad pamatytumėte, kurie."))
            else:
                self.warning.configure(fg=th.TEAL, text=T("Visi trinamų valymo archyvų failai dar yra šaltinyje arba kopijoje."))

    def update_delete_button(self):
        doomed = self.doomed()
        self.delete_button.configure(text=T(f"Ištrinti operacijų: {len(doomed)}"),
                                     state="normal" if doomed and not self.checking else "disabled")

    def show_selected(self):
        selection = self.tree.selection()
        item = self.items.get(selection[0]) if selection else None
        if not item:
            return
        run = item.run
        self.selected_run = run
        self.open_button.configure(state="normal")
        self.detail_title.configure(text=T("OPERACIJOS TURINYS: ") + run.id)
        kinds = sorted({relative.split("/", 1)[0] for relative, _ in run.entries})
        when = run.started.strftime("%Y-%m-%d %H:%M:%S")
        if run.finished:
            when += "–" + run.finished.strftime("%H:%M:%S" if run.finished.date() == run.started.date() else "%Y-%m-%d %H:%M:%S")
        lines = [display_path(run.path), T("Operacija vykdyta: ") + when + "  ·  "
                 + " · ".join(T(CONTENT_LABELS.get(kind, kind)) for kind in kinds)]
        unique_entries = (self.unique or {}).get(run.id)
        checked = unique_entries is not None
        unique_set = {relative for relative, _ in unique_entries} if checked else set()
        if checked:
            lines.append(T(f"Tik archyve: {len(unique_entries)} failų (") + format_size(sum(s for _, s in unique_entries))
                         + T(f") · yra ir kitur: {len(run.entries) - len(unique_entries)}"))
        elif run.mode == "cleanup" and item.action == "delete" and self.checking:
            lines.append(T("Tikrinama, ar failai yra kitur…"))
        if run.problem:
            lines.append(T(run.problem))
        self.detail_info.configure(text="\n".join(line for line in lines if line))
        self.files.delete(*self.files.get_children())
        self.file_rows = {}
        self.file_detail.configure(text=T("Pažymėkite failą, kad pamatytumėte visą jo kelią."))
        entries = sorted(run.entries, key=lambda entry: (entry[0] not in unique_set, entry[0].casefold()))
        measure = tkfont.Font(family=FONT, size=10).measure
        widest = {"path": S(520), "where": S(420)}
        for relative, size in entries[:self.MAX_LISTED_FILES]:
            shown = relative.split("/", 1)[1] if "/" in relative else relative
            if checked:
                if relative in unique_set:
                    tag, where = "unique", T("Tik archyve")
                else:
                    tag, where = "elsewhere", self.found.get((run.id, relative), T("Yra kitur"))
            else:
                tag, where = "", ""
            row = self.files.insert("", "end", tags=(tag,), values=(shown, format_size(size), where))
            self.file_rows[row] = (relative, where)
            widest["path"] = max(widest["path"], measure(shown) + S(24))
            widest["where"] = max(widest["where"], measure(where) + S(24))
        for key, width in widest.items():
            self.files.column(key, width=min(width, S(4000)))
        self.files.xview_moveto(0)
        if len(entries) > self.MAX_LISTED_FILES:
            self.files.insert("", "end", values=(T(f"… ir dar {len(entries) - self.MAX_LISTED_FILES} failų. Visą turinį matysite atvėrę aplanką."), "", ""))

    def show_file_detail(self):
        selection = self.files.selection()
        info = self.file_rows.get(selection[0]) if selection else None
        if not info or self.selected_run is None:
            return
        relative, where = info
        lines = [T("Archyve: ") + display_path(self.selected_run.path.joinpath(*relative.split("/")))]
        if where:
            lines.append(T("Kur dar yra: ") + where)
        self.file_detail.configure(text="\n".join(lines))

    def open_selected(self):
        if self.selected_run is not None:
            self.app.open_path(display_path(self.selected_run.path))

    def confirm_delete(self):
        doomed = self.doomed()
        if not doomed or self.busy():
            return
        if self.app.busy:
            messagebox.showinfo(T("Vyksta operacija"), T("Palaukite, kol baigsis vykdoma operacija."), parent=self)
            return
        freed = format_size(sum(item.run.size for item in doomed))
        message = T(f"Negrįžtamai ištrinti senų operacijų: {len(doomed)}?") + f"\n\n{freed}\n"
        unique = [entry for item in doomed for entry in (self.unique or {}).get(item.run.id, [])]
        if unique:
            message += "\n" + T(f"Dėmesio: failų, kurių daugiau niekur nėra: {len(unique)}.") + "\n"
        message += "\n" + T("Ištrintų versijų atkurti nebus galima.")
        if not messagebox.askyesno(T("Patvirtinkite trynimą"), message, icon="warning", parent=self):
            return
        self.delete_button.configure(state="disabled")
        self.close_button.configure(text=T("Stabdyti"))
        self.set_status(T("Trinama…"))
        self.cancel_event = threading.Event()
        cancel, plan, settings = self.cancel_event, list(self.plan), self.settings

        def job():
            try:
                report = prune(self.archive, plan, settings, cancel=cancel,
                               log_directory=self.app.data_directory / "logs")
                self.events.put(("pruned", report))
            except Exception as error:
                self.events.put(("error", str(error)))
        self.worker = threading.Thread(target=job, name="archive-prune", daemon=False)
        self.worker.start()

    def show_result(self, report):
        self.close_button.configure(text=T("Uždaryti"))
        failures = [f"{item['path']}: {item['message']}" for item in report["items"] if item["status"] == "failed"]
        self.result_text = T(f"Ištrinta: {report['completed']}  ·  Klaidų: {report['failed']}  ·  "
                             f"Sustabdyta: {report['cancelled']}. Išsamiau – veiksmų istorijoje.")
        self.set_status()
        if failures:
            self.app.show_errors(failures)
        if report.get("log_error"):
            messagebox.showwarning(T("Žurnalas"), T(report["log_error"]), parent=self)
        if not self.close_requested:
            self.start_listing()

    def request_close(self):
        if self.busy():
            self.cancel_event.set()
            self.close_requested = True
            self.set_status(T("Stabdoma…"))
            return
        self.destroy_dialog()

    def destroy_dialog(self):
        try:
            self.after_cancel(self.poll_id)
        except (tk.TclError, AttributeError):
            pass
        self.cancel_event.set()
        if getattr(self.app, "prune_window", None) is self:
            self.app.prune_window = None
        self.destroy()

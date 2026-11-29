"""Native desktop interface. All Tk calls stay on the main thread.

Split into modules: ui_theme (colours, scale, small widgets), ui_dialogs,
ui_filelist (file table), ui_settings and ui_history (pages). BackupApp keeps
the window shell, workspace, background work and event loop.
"""
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, messagebox, ttk
from config import APP_NAME, APP_VERSION, Settings, save_settings, state_directory
from file_icons import FileIcons
from file_ops import BackupError, Cancelled, action_label, compare, eligible, execute, recommended, versions_root
from retention import archive_root, rules_enabled
import backup_state
import dpi
from integrity import summary as verify_summary, verify_backup
from utils import MODE_LABELS, STATUS_LABELS, export_csv, format_date, open_folder
from ui_theme import FONT, S, T, fit_window, format_size, set_appearance, detect_scale, UiTextVar, PathTextVar, label, ThemedButton, button, card, SlimProgress
from ui_dialogs import ExclusionsDialog, PruneDialog
from ui_filelist import ColumnWidths, FileListMixin
from ui_settings import SettingsPageMixin
from ui_history import HistoryPageMixin
import ui_theme as th


class BackupApp(FileListMixin, SettingsPageMixin, HistoryPageMixin):
    def __init__(self, root, settings: Settings, data_directory=None, demo=False, startup_warning=""):
        self.root = root
        self.settings = settings
        th.SCALE = detect_scale(root)
        self.row_height = S(38)
        # DPI the widgets are currently built for (per-monitor v2 rebuilds on change).
        self.dpi = self.tk_dpi()
        # Checked by poll_events: the window may open or be moved to a monitor with another scale.
        self.dpi_pending = True
        set_appearance(settings.language, settings.theme)
        self.data_directory = Path(data_directory) if data_directory else state_directory()
        self.demo = demo
        self.comparison = None
        self.selected = set()
        self.visible_rows = []
        self.row_map = {}
        self.busy = False
        self.activity = None
        self.restart_available = False
        self.compact = False
        self.density_id = None
        self.mode = "sync"
        self.page = "sync"
        self.events = queue.Queue()
        self.progress_lock = threading.Lock()
        self.latest_progress = None
        self.cancel_event = threading.Event()
        self.worker = None
        self.prune_window = None
        self.retention_prompt_pending = False
        self.sort_column = "relative"
        self.sort_reverse = False
        self.column_widths = {}
        # "list" = flat paths, "tree" = grouped by folder. Session-only, like column widths.
        self.view_mode = "list"
        self.collapsed = set()
        self.tree_dirs = []
        self.tree_inset = None
        self.source_var = PathTextVar(value=settings.source)
        self.destination_var = PathTextVar(value=settings.destination)
        self.overwrite_var = tk.BooleanVar(value=False)
        self.search_var = tk.StringVar()
        self.filter_var = tk.StringVar(value="Visi skirtumai")  # Stable internal filter key.
        self.filter_display_var = tk.StringVar(value=T("Visi skirtumai"))
        self.status_var = UiTextVar(value=T("Pasirinkite aplankus ir patikrinkite skirtumus."))
        self.heading_var = UiTextVar()
        self.subtitle_var = UiTextVar()
        self.root.title(f"{APP_NAME}{T(' • Failų kopijos')}")
        fit_window(self.root, 1440, 980, 1100, 760)
        self.root.configure(bg=th.BG)
        self.root.option_add("*Font", (FONT, 10))
        self.root.option_add("*Menu.background", th.WHITE)
        self.root.option_add("*Menu.foreground", th.INK)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.setup_styles()
        self.build_shell()
        self.show_page("sync")
        self.root.bind("<Configure>", self.window_resized, add="+")
        self.source_var.trace_add("write", lambda *args: self.invalidate("Šaltinis pakeistas. Patikrinkite skirtumus."))
        self.destination_var.trace_add("write", lambda *args: self.invalidate("Kopijos aplankas pakeistas. Patikrinkite skirtumus."))
        self.search_var.trace_add("write", lambda *args: self.render_rows())
        self.filter_var.trace_add("write", lambda *args: self.render_rows())
        self.filter_var.trace_add("write", lambda *args: self.refresh_filter_indicator())
        self.filter_var.trace_add("write", lambda *args: self.filter_display_var.set(T(self.filter_var.get())))
        self.filter_display_var.trace_add("write", lambda *args: self.filter_changed())
        self.overwrite_var.trace_add("write", lambda *args: self.restore_mode_changed())
        self.root.bind("<F5>", lambda event: self.start_scan() if self.page in MODE_LABELS and not self.busy else None)
        self.root.bind("<Control-f>", self.focus_search)
        self.poll_id = self.root.after(75, self.poll_events)
        if not demo:
            self.show_stale_reminder()
        if startup_warning:
            self.root.after(200, lambda: messagebox.showwarning(T("Nustatymai"), T(startup_warning), parent=root))

    def setup_styles(self):
        self.file_icons = FileIcons(self.root, self.settings.theme == "dark", th.SCALE)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TEntry", fieldbackground=th.ENTRY_BG, foreground=th.INK, background=th.ENTRY_BG, insertcolor=th.INK, bordercolor=th.LINE,
                        lightcolor=th.LINE, darkcolor=th.LINE, padding=7)
        style.map("TEntry", bordercolor=[("focus", th.TEAL)])
        style.configure("TCombobox", fieldbackground=th.ENTRY_BG, background=th.ENTRY_BG, foreground=th.INK,
                        bordercolor=th.LINE, arrowcolor=th.MUTED, padding=6)
        style.map("TCombobox", fieldbackground=[("readonly", th.ENTRY_BG)], background=[("readonly", th.ENTRY_BG)],
                  foreground=[("readonly", th.INK)], selectbackground=[("readonly", th.ENTRY_BG)], selectforeground=[("readonly", th.INK)])
        self.root.option_add("*TCombobox*Listbox.background", th.ENTRY_BG)
        self.root.option_add("*TCombobox*Listbox.foreground", th.INK)
        self.root.option_add("*TCombobox*Listbox.selectBackground", th.SELECT_BG)
        self.root.option_add("*TCombobox*Listbox.selectForeground", th.INK)
        style.configure("TSpinbox", fieldbackground=th.ENTRY_BG, foreground=th.INK, background=th.ENTRY_BG,
                        arrowsize=18, arrowcolor=th.INK, bordercolor=th.LINE, padding=6)
        style.map("TSpinbox", fieldbackground=[("readonly", th.ENTRY_BG)], foreground=[("readonly", th.INK)],
                  arrowcolor=[("disabled", th.DISABLED_FG), ("pressed", th.TEAL), ("active", th.TEAL)],
                  background=[("disabled", th.DISABLED_BG), ("active", th.HOVER_BG)])
        style.configure("Treeview", font=(FONT, 10), background=th.WHITE, fieldbackground=th.WHITE,
                        foreground=th.INK, borderwidth=0, rowheight=self.row_height)
        style.configure("Treeview.Heading", font=(FONT, 9, "bold"), background=th.HEADING_BG, foreground=th.MUTED,
                        relief="flat", padding=(10, 11))
        style.map("Treeview", background=[("selected", th.SELECT_BG)], foreground=[("selected", th.INK)])
        style.map("Treeview.Heading", background=[("active", th.HOVER_BG)], foreground=[("active", th.INK)])
        # Flat rows: omit the native indentation/expand arrow, keep our image gutter.
        style.layout("Files.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.text", {"side": "left", "sticky": ""})]})])
        # Folder tree view: the same gutter preceded by the native expand arrow.
        style.layout("FilesTree.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.indicator", {"side": "left", "sticky": ""}),
            ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.text", {"side": "left", "sticky": ""})]})])
        style.configure("Horizontal.TProgressbar", background=th.TEAL, troughcolor=th.LINE, borderwidth=0,
                        lightcolor=th.TEAL, darkcolor=th.TEAL, thickness=5)
        style.configure("TCheckbutton", background=th.BG, foreground=th.INK)
        style.configure("TRadiobutton", background=th.WHITE, foreground=th.INK)
        style.map("TRadiobutton", background=[("active", th.WHITE)], foreground=[("active", th.INK)])
        for orientation in ("Vertical", "Horizontal"):
            name = f"{orientation}.TScrollbar"
            style.configure(name, background=th.LINE, troughcolor=th.WHITE, bordercolor=th.LINE,
                            darkcolor=th.LINE, lightcolor=th.LINE, arrowcolor=th.MUTED, relief="flat", gripcount=0)
            style.map(name, background=[("active", th.HOVER_BG), ("pressed", th.SELECT_BG)],
                      arrowcolor=[("active", th.INK)])

    def build_shell(self):
        sidebar = tk.Frame(self.root, bg=th.NAV, width=S(212))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        brand = tk.Frame(sidebar, bg=th.NAV)
        brand.pack(fill="x", padx=23, pady=(31, 6))
        mark = tk.Canvas(brand, width=39, height=39, bg=th.NAV, highlightthickness=0)
        mark.pack(side="left", padx=(0, 10))
        mark.create_oval(1, 1, 38, 38, fill="#9AE0C8", outline="")
        mark.create_text(19, 19, text="B", font=(FONT, 21, "bold"), fill=th.NAV)
        label(brand, "BackUp", size=19, color=th.NAV_TEXT, bold=True).pack(side="left")
        label(sidebar, "S T U D I O", size=9, color="#86A5AE").pack(anchor="w", padx=69)
        label(sidebar, "DARBO SRITIS", size=8, color="#799AA4", bold=True).pack(anchor="w", padx=24, pady=(43, 12))
        self.nav_buttons = {}
        titles = [("sync", "Sinchronizavimas"), ("restore", "Atkūrimas"), ("cleanup", "Kopijos valymas")]
        for key, title in titles:
            self.nav_buttons[key] = self.nav_button(sidebar, title, key)
        tk.Frame(sidebar, bg=th.NAV_ACTIVE, height=1).pack(fill="x", padx=24, pady=22)
        for key, title in [("history", "Veiksmų istorija"), ("settings", "Nustatymai")]:
            self.nav_buttons[key] = self.nav_button(sidebar, title, key)
        bottom = tk.Frame(sidebar, bg=th.NAV)
        bottom.pack(side="bottom", fill="x", padx=24, pady=25)
        label(bottom, "●  Vietinė programa", size=9, color="#9AE0C8").pack(anchor="w")
        label(bottom, "Jūsų failai jūsų įrenginiuose.", size=8, color="#86A5AE").pack(anchor="w", pady=(6, 16))
        label(bottom, f"{T('VERSIJA')} {APP_VERSION}", size=8, color="#6F919C").pack(anchor="w")
        self.main = tk.Frame(self.root, bg=th.BG)
        self.main.pack(side="left", fill="both", expand=True, padx=28, pady=24)
        header = self.header = tk.Frame(self.main, bg=th.BG)
        header.pack(fill="x", pady=(0, 18))
        left = tk.Frame(header, bg=th.BG)
        left.pack(side="left", fill="x", expand=True)
        self.heading_label = label(left, textvariable=self.heading_var, size=25, bold=True)
        self.heading_label.pack(anchor="w")
        self.subtitle_label = label(left, textvariable=self.subtitle_var, color=th.MUTED)
        self.subtitle_label.pack(anchor="w", pady=(5, 0))
        if self.demo:
            label(header, "  DEMONSTRACIJA  ", color=th.TEAL, bold=True, size=9, bg=th.TEAL_LIGHT, pady=8).pack(side="right")
        self.content = tk.Frame(self.main, bg=th.BG)
        self.content.pack(fill="both", expand=True)

    def nav_button(self, parent, title, key):
        widget = ThemedButton(parent, preserve_disabled_colors=True, text=T(title), command=lambda: self.show_page(key), bg=th.NAV, fg="#C4D5DB",
                           activebackground=th.NAV_ACTIVE, activeforeground=th.NAV_TEXT, disabledforeground=th.DISABLED_FG,
                           font=(FONT, 10), anchor="w", padx=17, pady=13, relief="flat", bd=0, highlightthickness=1,
                           highlightbackground=th.NAV, highlightcolor=th.TEAL, cursor="hand2")
        widget.pack(fill="x", padx=12, pady=3)
        return widget

    def show_page(self, page):
        if self.busy:
            return
        self.close_expanded_list()
        self.page = page
        for key, nav in self.nav_buttons.items():
            nav.configure(bg=th.NAV_ACTIVE if key == page else th.NAV, fg=th.NAV_TEXT if key == page else "#C4D5DB",
                          highlightbackground=th.NAV_ACTIVE if key == page else th.NAV)
        for child in self.content.winfo_children():
            child.destroy()
        if page in MODE_LABELS:
            if page != self.mode:
                self.mode = page
                self.comparison = None
                self.selected.clear()
                self.status_var.set("Pasirinkite aplankus ir patikrinkite skirtumus.")
            self.heading_var.set(MODE_LABELS[page])
            self.subtitle_var.set({"sync": "Atnaujinkite kopiją. Matykite ir pasirinkite kiekvieną pakeitimą.",
                                   "restore": "Susigrąžinkite failus iš kopijos į šaltinio aplanką.",
                                   "cleanup": "Peržiūrėkite, ko šaltinyje nebėra, ir sutvarkykite kopiją."}[page])
            self.build_workspace()
        elif page == "settings":
            self.heading_var.set("Nustatymai")
            self.subtitle_var.set("Kopijavimo greitis, failų versijos ir programos elgsena.")
            self.build_settings()
        else:
            self.heading_var.set("Veiksmų istorija")
            self.subtitle_var.set("Atliktos operacijos, rezultatai ir išsaugotos failų versijos.")
            self.build_history()
        self.apply_density()
        self.schedule_density()

    def toggle_stat_filter(self, value):
        """A statistic card filters the list; clicking the active card again shows all differences."""
        self.filter_var.set("Visi skirtumai" if self.filter_var.get() == value else value)

    def refresh_filter_indicator(self):
        if self.page not in MODE_LABELS or not hasattr(self, "show_all_button") or not self.show_all_button.winfo_exists():
            return
        current = self.filter_var.get()
        for stat_card, color, filter_text in getattr(self, "stat_cards", {}).values():
            if stat_card.winfo_exists():
                stat_card.configure(highlightbackground=color if current == filter_text else th.LINE)
        if current == "Visi skirtumai":
            self.show_all_button.pack_forget()
        elif not self.show_all_button.winfo_ismapped():
            self.show_all_button.pack(side="right", padx=(0, 8), after=self.filter_combo)

    def filter_changed(self):
        display = self.filter_display_var.get()
        for key in ("Visi skirtumai", "Nauji šaltinyje", "Pakeisti", "Tik kopijoje",
                    "Vienodi", "Konfliktai", "Skaitymo problemos", "Pažymėti", "Visi elementai"):
            if T(key) == display and self.filter_var.get() != key:
                self.filter_var.set(key)
                break

    def build_workspace(self):
        self.workspace_controls = []
        self.density_buttons = []
        self.density_titles = []
        panel = card(self.content)
        panel.pack(fill="x", pady=(0, 8))
        paths = tk.Frame(panel, bg=th.WHITE)
        paths.pack(fill="x", padx=18, pady=(8, 4))
        paths.columnconfigure(0, weight=1, uniform="paths")
        paths.columnconfigure(2, weight=1, uniform="paths")
        for index, title, variable in ((0, "ŠALTINIS  ·  jūsų failai", self.source_var),
                                       (2, "ATSARGINĖ KOPIJA", self.destination_var)):
            cell = tk.Frame(paths, bg=th.WHITE)
            cell.grid(row=0, column=index, sticky="ew")
            title_label = label(cell, title, size=9, color=th.MUTED, bold=True)
            title_label.pack(anchor="w", pady=(0, 7))
            self.density_titles.append(title_label)
            field = tk.Frame(cell, bg=th.WHITE)
            field.pack(fill="x")
            entry = ttk.Entry(field, textvariable=variable, font=(FONT, 10))
            entry.pack(side="left", fill="x", expand=True)
            browse = button(field, "…", lambda var=variable: self.browse_root(var))
            browse.pack(side="left", padx=(6, 0))
            self.workspace_controls.extend([entry, browse])
            self.density_buttons.append(browse)
        label(paths, "←" if self.mode == "restore" else "→", size=21, color=th.TEAL).grid(row=0, column=1, padx=14, pady=(20, 0))
        tk.Frame(panel, bg=th.LINE, height=1).pack(fill="x", padx=18, pady=(3, 4))
        bottom = tk.Frame(panel, bg=th.WHITE)
        bottom.pack(fill="x", padx=18, pady=(0, 2))
        self.exclusion_label = label(bottom, "", size=9, color=th.MUTED)
        self.exclusion_label.pack(side="left")
        self.refresh_exclusion_label()
        edit = button(bottom, "Tvarkyti išimtis", self.open_exclusions)
        edit.pack(side="left", padx=(12, 0))
        self.workspace_controls.append(edit)
        self.density_buttons.append(edit)
        self.scan_button = button(bottom, "Tikrinti skirtumus", self.start_scan, primary=True)
        self.scan_button.pack(side="right")
        self.workspace_controls.append(self.scan_button)
        self.full_scan_button = button(bottom, "Pilna patikra", lambda: self.start_scan(full=True))
        self.full_scan_button.pack(side="right", padx=(0, 8))
        self.workspace_controls.append(self.full_scan_button)
        self.density_buttons.extend([self.scan_button, self.full_scan_button])
        if self.mode == "sync":
            # Re-reads the backup and compares it with the stored SHA-256 sums (read-only).
            self.verify_button = button(bottom, "Tikrinti kopijos vientisumą", self.start_verify)
            self.verify_button.pack(side="right", padx=(0, 8))
            self.workspace_controls.append(self.verify_button)
            self.density_buttons.append(self.verify_button)
        # Equal-height context row in every mode. Restore/cleanup no longer
        # take an extra panel's worth of vertical space away from the list.
        options = self.mode_options = tk.Frame(panel, bg=th.WHITE,
            height=max(32, tkfont.Font(family=FONT, size=10).metrics("linespace") + 12))
        options.pack(fill="x", padx=18, pady=(0, 4))
        options.pack_propagate(False)
        if self.mode == "restore":
            label(options, "Atkurti:", bold=True).pack(side="left")
            for text, value in (("Tik trūkstamus", False), ("Ir perrašyti esamus", True)):
                radio = ttk.Radiobutton(options, text=T(text), variable=self.overwrite_var, value=value)
                radio.pack(side="left", padx=9)
                self.workspace_controls.append(radio)
        else:
            text = ("Failai bus perkelti į versijų archyvą. Aplankai pašalinami tik kai lieka tušti."
                    if self.mode == "cleanup" else "Atnaujinkite kopiją. Matykite ir pasirinkite kiekvieną pakeitimą.")
            label(options, text, color=th.TEAL if self.mode == "cleanup" else th.MUTED,
                  anchor="w", size=9).pack(fill="both", expand=True)
        stats = tk.Frame(self.content, bg=th.BG)
        stats.pack(fill="x", pady=(0, 8))
        self.stat_values = {}
        self.stat_captions = {}
        self.stat_titles = {}
        self.stat_cards = {}
        for index, (key, title, color, filter_text) in enumerate([
            ("source_only", "NAUJI ŠALTINYJE", th.TEAL, "Nauji šaltinyje"),
            ("modified", "PAKEISTI", th.AMBER, "Pakeisti"),
            ("destination_only", "TIK KOPIJOJE", th.STATUS_BLUE, "Tik kopijoje"),
            ("identical", "VIENODI", th.MUTED, "Vienodi"),
        ]):
            stats.columnconfigure(index, weight=1, uniform="stats")
            stat_card = card(stats)
            stat_card.configure(highlightthickness=2)  # Constant width: only the colour marks the active filter.
            stat_card.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 6, 0 if index == 3 else 6))
            value = label(stat_card, "—", size=24, bold=True, color=color)
            value.pack(anchor="w", padx=15, pady=(10, 0))
            caption = label(stat_card, title, size=8, color=th.MUTED, bold=True)
            caption.pack(anchor="w", padx=15, pady=(0, 12))
            for widget in (stat_card, value, caption):
                widget.bind("<Button-1>", lambda event, val=filter_text: self.toggle_stat_filter(val))
                widget.configure(cursor="hand2")
            self.stat_values[key] = value
            self.stat_captions[key] = caption
            self.stat_titles[key] = title
            self.stat_cards[key] = (stat_card, color, filter_text)
        # Pack the action footer first to preserve it when the window is resized.
        footer = card(self.content)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        progress_strip = tk.Frame(footer, bg=th.LINE, height=5)
        progress_strip.pack(fill="x")
        progress_strip.pack_propagate(False)
        self.progressbar = SlimProgress(progress_strip)
        self.progressbar.pack(fill="both", expand=True)
        footer_top = tk.Frame(footer, bg=th.WHITE)
        footer_top.pack(fill="x", padx=16, pady=(12, 4))
        self.selection_label = label(footer_top, "Nieko nepažymėta", bold=True)
        self.selection_label.pack(side="left")
        self.execute_button = button(footer_top, "Kopijuoti pasirinktus", self.confirm_execute, primary=True)
        self.execute_button.pack(side="right")
        self.cancel_button = button(footer_top, "Stabdyti", self.cancel_work)
        self.cancel_button.pack(side="right", padx=(0, 8))
        self.density_buttons.extend([self.execute_button, self.cancel_button])
        self.cancel_button.configure(state="disabled")
        self.status_label = label(footer, textvariable=self.status_var, color=th.MUTED, size=9, anchor="w")
        self.status_label.pack(fill="x", padx=16, pady=(0, 12))
        self.status_label.bind("<Configure>", lambda event: self.status_label.configure(wraplength=max(300, event.width - 10)))
        table_card = card(self.content)
        table_card.pack(fill="both", expand=True)
        tools = tk.Frame(table_card, bg=th.WHITE)
        tools.pack(fill="x", padx=14, pady=(8, 6))
        self.search_entry = ttk.Entry(tools, textvariable=self.search_var, font=(FONT, 10), width=25)
        self.search_entry.pack(side="left", fill="x", expand=True)
        label(tools, "Paieška pagal kelią", size=8, color=th.MUTED).pack(side="left", padx=(8, 14))
        self.filter_display_var.set(T(self.filter_var.get()))
        self.filter_combo = ttk.Combobox(tools, textvariable=self.filter_display_var, state="readonly", width=18,
                                        values=[T(key) for key in ("Visi skirtumai", "Nauji šaltinyje", "Pakeisti",
                                                              "Tik kopijoje", "Vienodi", "Konfliktai", "Skaitymo problemos", "Pažymėti", "Visi elementai")])
        self.filter_combo.pack(side="right")
        self.show_all_button = button(tools, "✕ Rodyti visus skirtumus", lambda: self.filter_var.set("Visi skirtumai"))
        self.show_all_button.configure(pady=3, padx=8, font=(FONT, 9))
        self.refresh_filter_indicator()
        selection_tools = tk.Frame(table_card, bg=th.WHITE)
        selection_tools.pack(fill="x", padx=14, pady=(0, 7))
        self.select_all_button = button(selection_tools, "Pažymėti rodomus", self.select_visible)
        self.select_all_button.configure(pady=5, padx=8, font=(FONT, 9))
        self.select_all_button.pack(side="left")
        self.clear_button = button(selection_tools, "Nuimti žymas", self.clear_selection)
        self.clear_button.configure(pady=5, padx=8, font=(FONT, 9))
        self.clear_button.pack(side="left", padx=5)
        self.export_button = button(selection_tools, "Eksportuoti CSV", self.export_differences)
        self.export_button.configure(pady=5, padx=8, font=(FONT, 9))
        self.export_button.pack(side="right")
        self.expand_button = button(selection_tools, "Išplėsti sąrašą", self.open_expanded_list)
        self.expand_button.configure(pady=5, padx=8, font=(FONT, 9))
        self.expand_button.pack(side="right", padx=8)
        self.view_button = button(selection_tools, self.view_button_text(), self.toggle_view)
        self.view_button.configure(pady=5, padx=8, font=(FONT, 9))
        self.view_button.pack(side="right")
        self.workspace_controls.extend([self.select_all_button, self.clear_button, self.export_button])
        self.detail_var = UiTextVar(value=T("Pažymėkite eilutę – čia matysite failo informaciją ir veiksmo paaiškinimą."))
        self.detail_area = tk.Frame(table_card, bg=th.WHITE)
        self.detail_area.pack(side="bottom", fill="x", padx=14, pady=8)
        detail = tk.Text(self.detail_area, height=3, wrap="word", bg=th.WHITE, fg=th.MUTED,
                         font=(FONT, 9), relief="flat", borderwidth=0, highlightthickness=0)
        self.detail_label = detail
        detail.pack(side="left", fill="x", expand=True)
        detail_scroll = ttk.Scrollbar(self.detail_area, command=detail.yview)
        detail_scroll.pack(side="right", fill="y")
        detail.configure(yscrollcommand=detail_scroll.set)
        variable = self.detail_var
        def update_detail(*_):
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", variable.get())
            detail.configure(state="disabled")
            detail.yview_moveto(0)
        trace = variable.trace_add("write", update_detail)
        detail.bind("<Destroy>", lambda event: variable.trace_remove("write", trace))
        update_detail()
        self.table_count = label(table_card, "", size=8, color=th.MUTED, anchor="w")
        self.table_count.pack(side="bottom", fill="x", padx=14, pady=(6, 0))
        holder = tk.Frame(table_card, bg=th.WHITE)
        holder.pack(fill="both", expand=True)
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(holder, columns=("check", "relative", "status", "source", "destination", "action"),
                                 displaycolumns=("relative", "status", "source", "destination", "action"),
                                 show="tree headings", style=self.tree_style(), selectmode="browse", height=6)
        self.tree.column("#0", width=S(72), minwidth=S(72), stretch=False)
        self.tree.heading("#0", text="✓", anchor="w", command=self.select_visible)
        definitions = [("check", "✓", 36, "center"), ("relative", "FAILAS / APLANKAS", S(295), "w"),
                       ("status", "BŪSENA", S(145), "w"), ("source", "ŠALTINIS", S(113), "e"),
                       ("destination", "KOPIJA", S(113), "e"), ("action", "PAŽYMĖJUS", S(170), "w")]
        for key, title, width, anchor in definitions:
            self.tree.heading(key, text=T(title), anchor=anchor,
                              command=lambda col=key: self.select_visible() if col == "check" else self.sort_rows(col))
            minimum = {"check": 36, "relative": S(210), "status": S(95), "source": S(72), "destination": S(72),
                       "action": S(100)}[key]
            self.tree.column(key, width=width, minwidth=minimum, anchor=anchor, stretch=False)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(holder, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.tree.tag_configure("source_only", foreground=th.TEAL)
        self.tree.tag_configure("modified", foreground=th.AMBER)
        self.tree.tag_configure("destination_only", foreground=th.STATUS_BLUE)
        self.tree.tag_configure("identical", foreground=th.MUTED)
        self.tree.tag_configure("conflict", foreground=th.RED)
        self.tree.tag_configure("unreadable", foreground=th.RED)
        self.tree.bind("<Button-1>", self.tree_click)
        self.tree.bind("<Double-1>", self.tree_double_click)
        self.tree.bind("<space>", self.tree_space)
        self.tree.bind("<<TreeviewSelect>>", self.show_detail)
        self.tree.bind("<Button-3>", self.context_menu)
        self.tree.bind("<Return>", self.detail_popup)
        self.tree.bind("<<TreeviewOpen>>", lambda event: self.root.after_idle(self.sync_collapsed, self.tree))
        self.tree.bind("<<TreeviewClose>>", lambda event: self.root.after_idle(self.sync_collapsed, self.tree))
        self.main_column_widths = ColumnWidths(self.tree, self.column_widths.setdefault("main", {}))
        self.tree.bind("<Configure>", lambda event: self.schedule_density(), add="+")
        self.refresh_stats()
        self.render_rows()

    def window_resized(self, event):
        if event.widget is self.root:
            self.schedule_density()
            self.dpi_pending = True

    def tk_dpi(self):
        try:
            return int(round(self.root.winfo_fpixels("1i")))
        except tk.TclError:
            return 96

    def check_dpi(self):
        """Per-monitor v2: redraw at the new DPI after the window moved to another monitor."""
        if not dpi.per_monitor() or not self.root.winfo_exists():
            self.dpi_pending = False
            return
        current = dpi.window_dpi(self.root)
        if not current or current == self.dpi:
            self.dpi_pending = False
            return
        # Rebuilding destroys every window: wait for running work and open dialogs.
        dialogs = [child for child in self.root.winfo_children() if isinstance(child, tk.Toplevel)]
        if self.busy or dialogs:
            self.dpi_pending = True
            return
        self.apply_dpi(current)

    def apply_dpi(self, value):
        ratio = value / max(1, self.dpi)
        self.dpi_pending = False
        self.dpi = value
        self.root.tk.call("tk", "scaling", value / 72.0)
        th.SCALE = detect_scale(self.root)
        self.row_height = S(38)
        width, height = self.root.winfo_width(), self.root.winfo_height()
        zoomed = self.root.wm_state() == "zoomed"
        self.apply_appearance(keep_status=True)
        # Windows suggests the same ratio in WM_DPICHANGED; Tk does not apply it itself.
        if width > 1 and height > 1 and not zoomed:
            th.rescale_window(self.root, width * ratio, height * ratio, 1100, 760)

    def show_stale_reminder(self):
        message = backup_state.stale_message(self.data_directory, self.settings.source, self.settings.destination,
                                             self.settings.stale_days)
        if message and self.page in MODE_LABELS:
            self.status_var.set(message)
            self.status_label.configure(fg=th.AMBER)

    def schedule_density(self):
        if self.density_id is None:
            self.density_id = self.root.after_idle(self.check_density)

    def check_density(self):
        self.density_id = None
        compact = self.root.winfo_height() < S(880)
        if self.page in MODE_LABELS and self.tree.winfo_exists() and self.tree.winfo_height() > 1:
            # Use the actual table allocation as well as the window height (DPI,
            # translated text and footer wrapping all affect the available space).
            heading = tkfont.Font(family=FONT, size=9, weight="bold").metrics("linespace") + 24
            target = heading + 5 * getattr(self, "row_height", S(38))
            threshold = target + (S(120) if self.compact else 0)
            compact = compact or self.tree.winfo_height() < threshold
        if compact != self.compact:
            self.compact = compact
            self.apply_density()

    def apply_density(self):
        """Keep the file table usable on laptop screens with limited height."""
        workspace = self.page in MODE_LABELS
        self.main.pack_configure(pady=6 if self.compact else 12 if workspace else 24)
        self.header.pack_configure(pady=(0, 6 if self.compact else 10 if workspace else 18))
        self.heading_label.configure(font=(FONT, 18 if self.compact else 25, "bold"))
        # Compact mode: slimmer buttons and labels so the file list keeps at least five rows.
        for widget in getattr(self, "density_buttons", ()):
            if widget.winfo_exists():
                widget.configure(pady=4 if self.compact else 9)
        for widget in getattr(self, "density_titles", ()):
            if widget.winfo_exists():
                widget.pack_configure(pady=(0, 3 if self.compact else 7))
        if self.compact or workspace:
            self.subtitle_label.pack_forget()
        else:
            self.subtitle_label.pack(anchor="w", pady=(5, 0))
        if self.page not in MODE_LABELS:
            return
        for key, value in self.stat_values.items():
            caption = self.stat_captions[key]
            value.pack_forget()
            caption.pack_forget()
            value.configure(font=(FONT, 17 if self.compact else 20, "bold"))
            value.pack(side="left", padx=(10, 6), pady=6 if self.compact else 8)
            caption.pack(side="left", padx=(0, 8))
        self.detail_label.configure(height=2 if self.compact else 3)
        self.detail_area.pack_configure(pady=3 if self.compact else 8)
        if self.compact:
            self.table_count.pack_forget()
        elif not self.table_count.winfo_manager():
            self.table_count.pack(side="bottom", fill="x", padx=14, pady=(6, 0), before=self.detail_area)

    def detail_popup(self, event=None):
        row = self.row_map.get(self.tree.focus())
        if row:
            def details(info):
                return f"{format_size(info.size)}\n{format_date(info.mtime_ns)}" if info else T("Nėra")
            messagebox.showinfo(T("Failo informacija"),
                f"{row.relative}\n\n{T('Šaltinis: ')}\n{details(row.source)}\n\n{T('Kopija: ')}\n{details(row.destination)}"
                f"\n\n{T('Pažymėjus: ')}{T(action_label(row, self.mode, self.overwrite_var.get()))}"
                f"\n{T(row.problem)}", parent=self.root)
        return "break"

    def current_settings(self):
        return replace(self.settings, source=self.source_var.get().strip(), destination=self.destination_var.get().strip(),
                       exclusions=list(self.settings.exclusions))

    def persist_settings(self):
        self.settings = self.current_settings()
        try:
            save_settings(self.settings, self.data_directory)
            return True
        except (OSError, ValueError) as error:
            messagebox.showerror(T("Nustatymai neišsaugoti"), T(str(error)), parent=self.root)
            return False

    def browse_root(self, variable):
        current = Path(variable.get()).expanduser()
        chosen = filedialog.askdirectory(title=T("Pasirinkite aplanką"), mustexist=variable is self.source_var and self.mode != "restore",
                                         initialdir=current if current.is_dir() else Path.home(), parent=self.root)
        if chosen:
            variable.set(chosen)

    def open_prune(self, prompt=False):
        if self.busy:
            return
        if self.prune_window is not None and self.prune_window.winfo_exists():
            if not prompt:
                self.prune_window.reveal()
            return
        try:
            root = archive_root(self.current_settings())
        except (BackupError, ValueError, OSError) as error:
            if not prompt:
                messagebox.showerror(T("Versijų archyvas"), T(str(error)), parent=self.root)
            return
        if root is None:
            if not prompt:
                messagebox.showinfo(T("Versijų archyvas"), T("Pasirinkus visą diską, nustatymuose nurodykite atskirą versijų aplanką už abiejų darbo diskų."), parent=self.root)
            return
        self.prune_window = PruneDialog(self, root, prompt=prompt)

    def open_exclusions(self):
        if not self.busy:
            self.exclusion_window = ExclusionsDialog(self)

    def refresh_exclusion_label(self):
        if self.page in MODE_LABELS and hasattr(self, "exclusion_label"):
            self.exclusion_label.configure(text=T(f"Nekopijuojami aplankai: {len(self.settings.exclusions)}"))

    def invalidate(self, message="Patikrinkite skirtumus iš naujo."):
        self.comparison = None
        self.selected.clear()
        self.status_var.set(message)
        if self.page in MODE_LABELS:
            self.refresh_stats()
            self.render_rows()

    def refresh_stats(self):
        if self.page not in MODE_LABELS:
            return
        for key, widget in self.stat_values.items():
            count = sum(row.status == key and row.kind == "file" for row in self.comparison.rows) if self.comparison else None
            widget.configure(text=str(count) if count is not None else "—")
            # The large number counts files; folders (e.g. empty ones left for cleanup) are shown beside the title.
            folders = sum(row.status == key and row.kind == "directory" for row in self.comparison.rows) if self.comparison else 0
            caption = T(self.stat_titles[key]) + (f"  ·  {T('APLANKŲ')}: {folders}" if folders else "")
            self.stat_captions[key].configure(text=caption)

    def set_busy(self, busy):
        self.busy = busy
        for widget in self.workspace_controls:
            widget.configure(state="disabled" if busy else "normal")
        for widget in self.nav_buttons.values():
            widget.configure(state="disabled" if busy else "normal")
        self.cancel_button.configure(state="normal" if busy or self.restart_available else "disabled")
        self.cancel_button.configure(
            text=T("Tikrinti iš naujo" if not busy and self.restart_available else
                   "Nutraukti tikrinimą" if busy and self.activity in ("scan", "verify") else "Stabdyti"),
            command=self.start_scan if not busy and self.restart_available else self.cancel_work)
        self.refresh_selection()
        if getattr(self, "expanded_list", None):
            self.expanded_list.refresh()

    def receive_progress(self, data):
        # Coalesce progress; do not enqueue one Tk event per file or megabyte.
        with self.progress_lock:
            self.latest_progress = data

    def start_scan(self, completion_message="", full=False):
        if self.busy or self.page not in MODE_LABELS:
            return
        if not self.persist_settings():
            return
        settings = self.current_settings()
        mode = self.mode
        self.comparison = None
        self.selected.clear()
        self.refresh_stats()
        self.render_rows()
        self.cancel_event = threading.Event()
        self.activity = "scan"
        self.restart_available = False
        self.scan_completion_message = completion_message
        self.progressbar.configure(mode="indeterminate")
        self.progressbar.start(14)
        self.status_label.configure(fg=th.MUTED)
        self.status_var.set("Skaitomi aplankai ir tikrinamas failų turinys…" if full else
                            "Greita patikra: skaitomi aplankai ir pasikeitę failai…")
        self.set_busy(True)

        def job():
            try:
                result = compare(settings, mode=mode, cancel=self.cancel_event, notify=self.receive_progress,
                                 cache_file=self.data_directory / "hash_cache.sqlite3", use_cache=not full)
                self.events.put(("comparison", result))
            except Cancelled:
                self.events.put(("cancelled", "Palyginimas sustabdytas. Failai nepakeisti."))
            except Exception as error:
                self.events.put(("error", str(error)))
        self.worker = threading.Thread(target=job, name="backup-comparison", daemon=False)
        self.worker.start()

    def confirm_execute(self):
        if self.busy or not self.comparison or not self.selected:
            return
        rows = self.selected_rows()
        settings = self.current_settings()
        files = sum(row.kind == "file" for row in rows)
        folders = len(rows) - files
        overwrite = sum(row.status == "modified" for row in rows)
        target = self.comparison.source if self.mode == "restore" else self.comparison.destination
        description = f"Veiksmas: {T(MODE_LABELS[self.mode])}\nPaskirtis: {target}\n\nFailų: {files}\nAplankų: {folders}\nPerrašomų failų: {overwrite}\n"
        if (self.mode == "cleanup" and files) or settings.keep_versions and overwrite:
            try:
                archive = versions_root(settings, self.comparison)
            except (BackupError, ValueError) as error:
                messagebox.showerror(T("Versijų archyvas"), T(str(error)), parent=self.root)
                return
            description += f"\nIšsaugomų versijų aplankas:\n{archive}\n"
        elif overwrite:
            description += f"\n{T('Ankstesnės perrašomų failų versijos nebus išsaugotos.')}\n"
        if self.mode == "cleanup":
            description += f"\n{T('Failai bus perkelti į archyvą. Netušti aplankai bus palikti.')}\n"
        description += "\nVykdyti lentelėje pažymėtus veiksmus?"
        if not messagebox.askyesno(T("Patvirtinkite pasirinktus veiksmus"), T(description), parent=self.root):
            return
        self.start_execute()

    def start_execute(self):
        """Called after the concrete selection has been reviewed and confirmed."""
        if self.busy or not self.comparison or not self.selected:
            return
        comparison = self.comparison
        selection = set(self.selected)
        settings = self.current_settings()
        overwrite = self.overwrite_var.get()
        self.cancel_event = threading.Event()
        self.activity = "execute"
        self.restart_available = False
        self.progressbar.configure(mode="determinate", value=0)
        self.status_var.set("Ruošiami pasirinkti veiksmai…")
        self.status_label.configure(fg=th.MUTED)
        self.set_busy(True)

        def job():
            try:
                result = execute(comparison, selection, settings, overwrite=overwrite, cancel=self.cancel_event,
                                 notify=self.receive_progress, log_directory=self.data_directory / "logs")
                self.events.put(("completed", result))
            except Cancelled:
                self.events.put(("cancelled", "Veiksmas sustabdytas. Patikrinkite skirtumus iš naujo."))
            except Exception as error:
                self.events.put(("error", str(error)))
        self.worker = threading.Thread(target=job, name="backup-execution", daemon=False)
        self.worker.start()

    def start_verify(self):
        """Read the whole backup and compare it with the SHA-256 sums of earlier scans."""
        if self.busy or self.page not in MODE_LABELS:
            return
        if not self.persist_settings():
            return
        settings = self.current_settings()
        self.cancel_event = threading.Event()
        self.activity = "verify"
        self.restart_available = False
        self.progressbar.configure(mode="indeterminate")
        self.progressbar.start(14)
        self.status_label.configure(fg=th.MUTED)
        self.status_var.set("Tikrinama kopija: skaitomi failai ir lyginami su išsaugotomis SHA-256 sumomis…")
        self.set_busy(True)

        def job():
            try:
                result = verify_backup(settings, self.data_directory / "hash_cache.sqlite3", cancel=self.cancel_event,
                                       notify=self.receive_progress, log_directory=self.data_directory / "logs")
                self.events.put(("verified", result))
            except Cancelled:
                self.events.put(("cancelled", "Kopijos patikra sustabdyta. Failai nepakeisti."))
            except Exception as error:
                self.events.put(("error", str(error)))
        self.worker = threading.Thread(target=job, name="backup-verification", daemon=False)
        self.worker.start()

    def finish_verify(self, report):
        message = verify_summary(report)
        if report.get("index_error"):
            message += " " + report["index_error"]
        self.status_var.set(message)
        if report["failed"]:
            self.status_label.configure(fg=th.RED)
            details = [f"{T(message)}"]
            details += [f"{item['path']}: {item['message']}" for item in report["items"]]
            if report.get("items_truncated"):
                details.append(f"Dar neparodyta: {report['items_truncated']}. Visas sąrašas – veiksmų istorijoje.")
            self.show_errors(details)
        else:
            self.status_label.configure(fg=th.TEAL)
            self.report_state_error(backup_state.record(self.data_directory, self.settings.source,
                                                        self.settings.destination, "verify"))
        if report.get("log_error"):
            messagebox.showwarning(T("Žurnalas"), T(report["log_error"]), parent=self.root)
        if report["corrupted"]:
            # The removed index entries make the next scan show these files as changed.
            self.invalidate(message)

    def report_state_error(self, error):
        if error:
            messagebox.showwarning(T("Kopijos būsena"), T(error), parent=self.root)

    def cancel_work(self):
        self.cancel_event.set()
        self.status_var.set("Stabdomas tikrinimas…" if self.activity in ("scan", "verify") else
                            "Stabdoma… Baigtos operacijos išliks, nebaigti laikini failai bus pašalinti.")
        self.cancel_button.configure(state="disabled")

    def poll_events(self):
        with self.progress_lock:
            progress, self.latest_progress = self.latest_progress, None
        if progress and self.page in MODE_LABELS and self.busy and not self.cancel_event.is_set():
            phase = progress["phase"]
            if phase == "scan":
                self.status_var.set(f"Skaitomi aplankai… Rasta: {progress['found']}  ·  {progress['path']}")
            elif phase == "verify":
                self.progressbar.stop()
                ratio = progress["bytes"] / progress["total_bytes"] if progress["total_bytes"] else progress["done"] / max(1, progress["total"])
                self.progressbar.configure(mode="determinate", value=min(99, ratio * 100))
                self.status_var.set(f"Tikrinama kopija: {progress['done']}/{progress['total']}  ·  "
                                    f"{format_size(progress['bytes'])} / {format_size(progress['total_bytes'])}  ·  {progress['path']}")
            elif phase == "hash":
                self.progressbar.stop()
                self.progressbar.configure(mode="determinate", value=100 * progress["done"] / max(1, progress["total"]))
                self.status_var.set(f"Tikrinamas turinys: {progress['done']}/{progress['total']}  ·  "
                                    f"Iš indekso: {progress.get('reused', 0)}  ·  {progress['path']}")
            else:
                ratio = progress["bytes"] / progress["total_bytes"] if progress["total_bytes"] else progress["done"] / max(1, progress["total"])
                self.progressbar.configure(value=min(99, ratio * 100))
                speed = progress["bytes"] / max(0.1, progress["elapsed"])
                remaining = max(0, progress["total_bytes"] - progress["bytes"]) / speed if speed else 0
                eta = f"~{int(remaining // 60)} min {int(remaining % 60)} s" if speed and remaining else "tikrinama"
                self.status_var.set(f"Atlikta: {progress['done']}/{progress['total']}  ·  {format_size(progress['bytes'])}  ·  {format_size(int(speed))}/s  ·  Liko: {eta}")
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            self.progressbar.stop()
            self.progressbar.configure(mode="determinate", value=100 if kind in ("comparison", "completed", "verified") else 0)
            finished, self.activity = self.activity, None
            self.restart_available = kind == "cancelled" and finished != "verify"
            self.set_busy(False)
            if kind == "comparison":
                self.comparison = value
                if backup_state.up_to_date(value):
                    # Nothing left to copy: this pair is fully backed up now.
                    self.report_state_error(backup_state.record(self.data_directory, self.settings.source,
                                                                self.settings.destination, "backup"))
                self.selected = ({row.relative for row in value.rows if recommended(row, self.mode, self.overwrite_var.get())}
                                 if not value.blocked else set())
                self.refresh_stats()
                self.render_rows()
                if value.errors:
                    self.status_label.configure(fg=th.RED)
                    available = sum(eligible(row, self.mode, self.overwrite_var.get()) for row in value.rows)
                    protected = sum(row.status == "unreadable" for row in value.rows)
                    self.status_var.set((self.scan_completion_message + "  " if self.scan_completion_message else "") +
                        f"Skaitymo klaidų: {len(value.errors)}" +
                        (". Veiksmai užblokuoti; sutvarkykite klaidas arba pridėkite išimtis." if value.blocked else
                         f"  ·  Galimi veiksmai: {available}  ·  Apsaugoti įrašai: {protected}"))
                    self.show_errors(value.errors)
                else:
                    conflicts = sum(row.status == "conflict" for row in value.rows)
                    message = self.scan_completion_message or "Skirtumai nustatyti. Pasirinkite failus; veiksmas rodomas paskutiniame stulpelyje."
                    message += f" Iš indekso: {value.reused_hashes}; perskaityta: {value.verified_hashes}"
                    if value.skipped_hashes:
                        # One-sided files and different sizes need no content comparison.
                        message += f"; aiškūs skirtumai (neskaityta): {value.skipped_hashes}"
                    message += "."
                    if conflicts:
                        message += f" Tipo konfliktų: {conflicts}; šie elementai praleidžiami."
                    if value.cache_warning:
                        message += " " + value.cache_warning
                    self.status_var.set(message)
                    self.status_label.configure(fg=th.AMBER if value.cache_warning else th.TEAL)
            elif kind == "verified":
                self.finish_verify(value)
            elif kind == "completed":
                self.last_report = value
                if value.get("mode") == "sync" and value.get("state") == "completed":
                    self.report_state_error(backup_state.record(self.data_directory, self.settings.source,
                                                                self.settings.destination, "backup"))
                self.retention_prompt_pending = self.settings.prune_prompt and rules_enabled(self.settings)
                summary = (f"Atlikta: {value['completed']}  ·  Klaidų: {value['failed']}  ·  Praleista: {value['skipped']}"
                           f"  ·  Dėl skaitymo klaidų: {value.get('scan_skipped', 0)}"
                           f"  ·  Sustabdyta: {value['cancelled']}. Išsamiau – veiksmų istorijoje.")
                self.status_var.set(summary)
                self.invalidate(summary)
                if value.get("log_error"):
                    messagebox.showwarning(T("Žurnalas"), T(value["log_error"]), parent=self.root)
                if value["failed"]:
                    self.show_errors([f"{item['path']}: {item['message']}" for item in value["items"] if item["status"] == "failed"])
                self.start_scan(completion_message=summary)
            else:
                self.invalidate(value)
                self.status_label.configure(fg=th.RED if kind == "error" else th.MUTED)
                if kind == "error":
                    messagebox.showerror(T("Veiksmas neatliktas"), T(value), parent=self.root)
        if self.dpi_pending and not self.busy:
            self.check_dpi()
        if self.retention_prompt_pending and not self.busy:
            # Offer (never perform) archive cleanup after the follow-up scan has finished.
            self.retention_prompt_pending = False
            self.open_prune(prompt=True)
        self.poll_id = self.root.after(75, self.poll_events)

    def show_errors(self, errors):
        dialog = tk.Toplevel(self.root)
        dialog.title(T("Patikrinkite šias problemas"))
        fit_window(dialog, 800, 390, 600, 320)
        dialog.configure(bg=th.BG)
        dialog.transient(self.root)
        label(dialog, "Problemos, kurioms reikia dėmesio", size=17, bold=True).pack(anchor="w", padx=22, pady=20)
        footer = tk.Frame(dialog, bg=th.BG)
        footer.pack(side="bottom", fill="x", padx=22, pady=16)
        label(footer, f"Klaidų: {len(errors)}", color=th.MUTED).pack(side="left")
        content = "\n\n".join(T(error) for error in errors)
        def copy_errors():
            dialog.clipboard_clear()
            dialog.clipboard_append(content)
            copy_button.configure(text=T("Nukopijuota"))
        button(footer, "Uždaryti", dialog.destroy, primary=True).pack(side="right")
        copy_button = button(footer, "Kopijuoti klaidas", copy_errors)
        copy_button.pack(side="right", padx=10)
        panel = tk.Frame(dialog, bg=th.BG)
        panel.pack(fill="both", expand=True, padx=22)
        scrollbar = ttk.Scrollbar(panel, orient="vertical")
        scrollbar.pack(side="right", fill="y")
        text = tk.Text(panel, font=(FONT, 10), bg=th.WHITE, fg=th.INK, bd=0, wrap="word", padx=12, pady=12,
                       yscrollcommand=scrollbar.set)
        text.pack(fill="both", expand=True)
        scrollbar.configure(command=text.yview)
        text.insert("1.0", content)
        text.configure(state="disabled")
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        return dialog

    def export_differences(self):
        if not self.comparison:
            messagebox.showinfo(T("Pirmiausia palyginkite"), T("Paspauskite „Tikrinti skirtumus“."), parent=self.root)
            return
        path = filedialog.asksaveasfilename(title=T("Eksportuoti šiuo metu rodomą sąrašą"), parent=self.root,
                                           defaultextension=".csv", filetypes=[(T("CSV lentelė"), "*.csv")],
                                           initialfile=f"{'Differences' if self.settings.language == 'en' else 'Skirtumai'}_{datetime.now():%Y%m%d_%H%M%S}.csv")
        if not path:
            return
        try:
            rows = []
            for row in self.visible_rows:
                rows.append([row.relative in self.selected, row.relative, row.kind, T(STATUS_LABELS[row.status]),
                             row.source.size if row.source else None, row.destination.size if row.destination else None,
                             format_date(row.source.mtime_ns if row.source else None),
                             format_date(row.destination.mtime_ns if row.destination else None),
                             T(action_label(row, self.mode, self.overwrite_var.get()))])
            export_csv(path, [T(value) for value in ("Pažymėtas", "Santykinis kelias", "Tipas", "Būsena", "Šaltinio dydis B", "Kopijos dydis B",
                              "Šaltinio data", "Kopijos data", "Veiksmas pažymėjus")], rows)
            self.status_var.set(f"Eksportuota eilučių: {len(rows)}  ·  {path}")
        except OSError as error:
            messagebox.showerror(T("Eksportas nepavyko"), T(str(error)), parent=self.root)

    def open_path(self, path):
        try:
            open_folder(path)
        except (OSError, ValueError) as error:
            messagebox.showerror(T("Aplankas nepasiekiamas"), T(str(error)), parent=self.root)

    def close(self):
        if self.busy:
            if messagebox.askyesno(T("Vyksta operacija"), T("Sustabdyti vykdomą operaciją?\nLangas liks atidarytas, kol bus saugiai baigta stabdyti."), parent=self.root):
                self.cancel_work()
            return
        if self.prune_window is not None and self.prune_window.winfo_exists():
            if self.prune_window.busy():
                self.prune_window.reveal()
                self.prune_window.request_close()
                return
            self.prune_window.destroy_dialog()
        self.persist_settings()
        self.root.after_cancel(self.poll_id)
        if self.density_id is not None:
            self.root.after_cancel(self.density_id)
            self.density_id = None
        self.root.destroy()

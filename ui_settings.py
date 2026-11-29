"""Settings page (BackupApp part)."""
from dataclasses import replace
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from config import APP_NAME, save_settings
from ui_theme import FONT, T, set_appearance, PathTextVar, label, button, card
import ui_theme as th


class SettingsPageMixin:
    def build_settings(self):
        footer = tk.Frame(self.content, bg=th.BG)
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        actions = tk.Frame(footer, bg=th.BG)
        actions.pack(fill="x")
        self.settings_save_button = button(actions, "Išsaugoti nustatymus", self.save_preferences, primary=True)
        self.settings_save_button.pack(side="left")
        button(actions, "Atverti programos duomenis", lambda: self.open_path(self.data_directory)).pack(side="left", padx=10)
        label(footer, "Nustatymai išlieka uždarius programą. Aplankus ir kopijavimo išimtis keiskite darbo lange.",
              size=9, color=th.MUTED, anchor="w").pack(fill="x", pady=(10, 0))

        scroll_area = tk.Frame(self.content, bg=th.BG)
        scroll_area.pack(fill="both", expand=True)
        self.settings_canvas = tk.Canvas(scroll_area, bg=th.BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(scroll_area, orient="vertical", command=self.settings_canvas.yview)
        scrollbar.pack(side="right", fill="y")
        self.settings_canvas.pack(side="left", fill="both", expand=True)
        self.settings_canvas.configure(yscrollcommand=scrollbar.set)
        panel = card(self.settings_canvas)
        panel_window = self.settings_canvas.create_window(0, 0, window=panel, anchor="nw")
        panel.bind("<Configure>", lambda event: self.settings_canvas.configure(scrollregion=self.settings_canvas.bbox("all")))
        self.settings_canvas.bind("<Configure>", lambda event: self.settings_canvas.itemconfigure(panel_window, width=event.width))
        body = tk.Frame(panel, bg=th.WHITE)
        body.pack(fill="x", padx=24, pady=23)
        label(body, "Failų versijos", size=17, bold=True).pack(anchor="w")
        self.keep_versions_var = tk.BooleanVar(value=self.settings.keep_versions)
        check = tk.Checkbutton(body, text=T("Išsaugoti esamus failus prieš perrašant"), variable=self.keep_versions_var,
                               bg=th.WHITE, fg=th.INK, activebackground=th.WHITE, activeforeground=th.INK,
                               selectcolor=th.WHITE, font=(FONT, 11), anchor="w", highlightthickness=0)
        check.pack(anchor="w", pady=(12, 5))
        label(body, "Galioja kopijavimui ir atkūrimui. Valymo metu failai visada archyvuojami.", color=th.MUTED, size=9).pack(anchor="w", padx=3)
        label(body, "VERSIJŲ APLANKAS", size=9, color=th.MUTED, bold=True).pack(anchor="w", pady=(22, 7))
        folder_line = tk.Frame(body, bg=th.WHITE)
        folder_line.pack(fill="x")
        self.versions_var = PathTextVar(value=self.settings.versions_directory)
        ttk.Entry(folder_line, textvariable=self.versions_var, font=(FONT, 10)).pack(side="left", fill="x", expand=True)
        def choose():
            path = filedialog.askdirectory(title=T("Atskiras versijų aplankas"), mustexist=False, parent=self.root)
            if path:
                self.versions_var.set(path)
        button(folder_line, "Pasirinkti…", choose).pack(side="left", padx=(10, 0))
        label(body, "Tuščia reikšmė: aplankas šalia kopijos, pvz., Copy.versions. Archyvas turi būti už abiejų darbo aplankų.",
              color=th.MUTED, size=9, wraplength=760, justify="left").pack(anchor="w", pady=(8, 0))
        label(body, "SENŲ VERSIJŲ SAUGOJIMAS", size=9, color=th.MUTED, bold=True).pack(anchor="w", pady=(22, 7))
        retention = tk.Frame(body, bg=th.WHITE)
        retention.pack(fill="x")
        self.keep_runs_var = tk.StringVar(value=str(self.settings.keep_runs))
        self.keep_days_var = tk.StringVar(value=str(self.settings.keep_days))
        self.max_versions_var = tk.StringVar(value=str(self.settings.max_versions_gb))
        for index, (title, variable, maximum, unit) in enumerate((
            ("Visada palikti paskutines operacijas", self.keep_runs_var, 1000, ""),
            ("Laikyti ne senesnes nei", self.keep_days_var, 3650, "d."),
            ("Didžiausias archyvo dydis", self.max_versions_var, 10000, "GB"),
        )):
            label(retention, title, bold=True).grid(row=index, column=0, sticky="w", pady=6)
            ttk.Spinbox(retention, from_=0, to=maximum, textvariable=variable, width=6).grid(row=index, column=1, padx=(20, 6))
            label(retention, unit).grid(row=index, column=2, sticky="w")
            label(retention, "0 = neribota", color=th.MUTED, size=9).grid(row=index, column=3, sticky="w", padx=(14, 0))
        self.prune_prompt_var = tk.BooleanVar(value=self.settings.prune_prompt)
        tk.Checkbutton(body, text=T("Pasiūlyti išvalyti po operacijos"), variable=self.prune_prompt_var,
                       bg=th.WHITE, fg=th.INK, activebackground=th.WHITE, activeforeground=th.INK,
                       selectcolor=th.WHITE, font=(FONT, 11), anchor="w", highlightthickness=0).pack(anchor="w", pady=(12, 5))
        label(body, "Paskutinės nurodyto skaičiaus operacijos niekada netrinamos. Senesnės trinamos, jei viršija "
              "dienų arba dydžio ribą; jei šių ribų nenustatėte – trinamos visos senesnės. "
              "Programa niekada netrina versijų pati: jei archyvas viršija ribas, po operacijos parodoma peržiūra – "
              "trinama tik jums patvirtinus. Rankiniu būdu: Veiksmų istorija → „Tvarkyti versijas…“. "
              "Nebaigtos operacijos niekada netrinamos.",
              color=th.MUTED, size=9, wraplength=760, justify="left").pack(anchor="w", padx=3)
        label(body, "PRIMINIMAS APIE KOPIJĄ", size=9, color=th.MUTED, bold=True).pack(anchor="w", pady=(22, 7))
        reminder = tk.Frame(body, bg=th.WHITE)
        reminder.pack(fill="x")
        self.stale_days_var = tk.StringVar(value=str(self.settings.stale_days))
        label(reminder, "Priminti, jei paskutinė kopija senesnė nei", bold=True).grid(row=0, column=0, sticky="w", pady=6)
        ttk.Spinbox(reminder, from_=0, to=365, textvariable=self.stale_days_var, width=6).grid(row=0, column=1, padx=(20, 6))
        label(reminder, "d.").grid(row=0, column=2, sticky="w")
        label(reminder, "0 = nepriminti", color=th.MUTED, size=9).grid(row=0, column=3, sticky="w", padx=(14, 0))
        label(body, "Paleidus programą primenama, jei pasirinktų aplankų kopija seniai atnaujinta. Kopija laikoma "
              "atnaujinta po sėkmingo kopijavimo arba patikros, kurioje neliko ką kopijuoti.",
              color=th.MUTED, size=9, wraplength=760, justify="left").pack(anchor="w", padx=3, pady=(4, 0))
        tk.Frame(body, bg=th.LINE, height=1).pack(fill="x", pady=24)
        label(body, "Kopijavimo elgsena", size=17, bold=True).pack(anchor="w", pady=(0, 14))
        grid = tk.Frame(body, bg=th.WHITE)
        grid.pack(fill="x")
        self.workers_var = tk.StringVar(value=str(self.settings.workers))
        self.retries_var = tk.StringVar(value=str(self.settings.retries))
        for index, title, variable, maximum, hint in [
            (0, "Lygiagrečios užduotys", self.workers_var, 16, "Pradžiai rekomenduojama 4. Lėtam HDD galite rinktis 1–2."),
            (1, "Bandymų skaičius", self.retries_var, 5, "Laikinai nepavykusi operacija pakartojama su trumpa pauze."),
        ]:
            label(grid, title, bold=True).grid(row=index, column=0, sticky="w", pady=10)
            ttk.Spinbox(grid, from_=1, to=maximum, textvariable=variable, width=5).grid(row=index, column=1, padx=20)
            label(grid, hint, color=th.MUTED, size=9, wraplength=450, justify="left").grid(row=index, column=2, sticky="w")
        label(body, "Greita patikra naudoja ankstesnes sumas nepakitusiems failams. Pilna patikra skaito visus failus. Kopijos turinys tikrinamas po kiekvieno kopijavimo.",
              color=th.TEAL, bg=th.TEAL_LIGHT, padx=14, pady=12, size=9).pack(fill="x", pady=(20, 0))
        tk.Frame(body, bg=th.LINE, height=1).pack(fill="x", pady=18)
        label(body, "Kalba ir išvaizda", size=17, bold=True).pack(anchor="w", pady=(0, 12))
        appearance = tk.Frame(body, bg=th.WHITE)
        appearance.pack(fill="x")
        self.language_var = tk.StringVar(value=self.settings.language)
        self.theme_var = tk.StringVar(value=self.settings.theme)
        for column, (title, variable, values) in enumerate((
            ("Kalba", self.language_var, (("lt", "Lietuvių"), ("en", "English"))),
            ("Aplinka", self.theme_var, (("light", "Šviesi"), ("dark", "Tamsi"))),
        )):
            group = tk.Frame(appearance, bg=th.WHITE)
            group.grid(row=0, column=column, sticky="w", padx=(0, 30))
            label(group, title, bold=True).pack(anchor="w", pady=(0, 7))
            for value, caption in values:
                radio = tk.Radiobutton(group, text=T(caption), variable=variable, value=value,
                               bg=th.WHITE, fg=th.INK, activebackground=th.WHITE, activeforeground=th.INK,
                               selectcolor=th.WHITE, highlightthickness=0, font=(FONT, 10))
                radio.pack(anchor="w", pady=2)
                if value == "dark":
                    self.settings_dark_radio = radio
        label(body, "Pakeitimai pritaikomi išsaugojus nustatymus.", color=th.MUTED, size=9).pack(anchor="w", pady=(10, 0))
        def wheel(event):
            direction = -1 if event.delta > 0 or getattr(event, "num", None) == 4 else 1
            self.settings_canvas.yview_scroll(direction, "units")
        def bind_wheel(widget):
            if not isinstance(widget, (tk.Entry, ttk.Entry, ttk.Spinbox)):
                widget.bind("<MouseWheel>", wheel, add="+")
                widget.bind("<Button-4>", wheel, add="+")
                widget.bind("<Button-5>", wheel, add="+")
            for child in widget.winfo_children():
                bind_wheel(child)
        bind_wheel(panel)
        bind_wheel(self.settings_canvas)

    def save_preferences(self):
        try:
            updated = replace(self.current_settings(), workers=int(self.workers_var.get()), retries=int(self.retries_var.get()),
                              keep_versions=self.keep_versions_var.get(), versions_directory=self.versions_var.get().strip(),
                              keep_runs=int(self.keep_runs_var.get() or 0), keep_days=int(self.keep_days_var.get() or 0),
                              max_versions_gb=int(self.max_versions_var.get() or 0), prune_prompt=self.prune_prompt_var.get(),
                              stale_days=int(self.stale_days_var.get() or 0),
                              language=self.language_var.get(), theme=self.theme_var.get()).validate()
            save_settings(updated, self.data_directory)
            appearance_changed = (updated.language, updated.theme) != (self.settings.language, self.settings.theme)
            self.settings = updated
            if appearance_changed:
                self.apply_appearance()
            messagebox.showinfo(T("Išsaugota"), T("Nustatymai išsaugoti."), parent=self.root)
        except (ValueError, OSError) as error:
            messagebox.showerror(T("Patikrinkite nustatymus"), T(str(error)), parent=self.root)

    def apply_appearance(self, keep_status=False):
        """Rebuild widgets on the Tk thread, preserving comparison and selection."""
        self.close_expanded_list()
        page = self.page
        status = self.status_var.get()
        set_appearance(self.settings.language, self.settings.theme)
        self.root.title(f"{APP_NAME}{T(' • Failų kopijos')}")
        self.root.configure(bg=th.BG)
        for widget in self.root.winfo_children():
            widget.destroy()
        self.setup_styles()
        self.build_shell()
        self.status_var.set("Turinys patikrintas. Pasirinkite failus; veiksmas rodomas paskutiniame stulpelyje."
                            if self.comparison else "Pasirinkite aplankus ir patikrinkite skirtumus.")
        if keep_status:
            # Same language: the already translated text stays valid (DPI change).
            tk.StringVar.set(self.status_var, status)
        elif self.comparison and self.comparison.errors:
            self.status_var.set(f"Skaitymo klaidų: {len(self.comparison.errors)}" +
                                (". Veiksmai užblokuoti; sutvarkykite klaidas arba pridėkite išimtis."
                                 if self.comparison.blocked else "; šie elementai praleidžiami."))
        self.show_page(page)

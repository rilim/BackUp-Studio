"""File table: column sizing, expanded list window and row rendering/selection."""
import tkinter as tk
from tkinter import ttk
from file_ops import action_label, eligible, parent_paths, recommended
from utils import MODE_LABELS, STATUS_LABELS, format_date
from ui_theme import S, T, fit_window, format_size, label, button
import ui_theme as th


def checkbox_hit(tree, event, inset=0):
    """Only the checkbox part of the gutter toggles; the type icon selects.

    inset: width of the expand arrow drawn before the image in the tree view.
    The cell bounds already include the indentation of nested rows.
    """
    if tree.identify_region(event.x, event.y) != "tree" or tree.identify_column(event.x) != "#0":
        return False
    row = tree.identify_row(event.y)
    bounds = tree.bbox(row, "#0") if row else ()
    # The icon image (checkbox, gap, type icon) is drawn at the display scale.
    return bool(bounds and S(12) + inset <= event.x - bounds[0] < S(34) + inset)


def indicator_width(tree, item):
    """Measure the expand-arrow area in front of the image; None if not visible."""
    bounds = tree.bbox(item, "#0") if item else ()
    if not bounds or bounds[0] < 0:
        return None
    x, y, width, height = bounds
    middle, start = y + height // 2, None
    for px in range(x, x + min(width, 200)):
        if tree.identify_column(px) != "#0":
            break  # Tk 9 data cells have their own (empty) image elements.
        element = str(tree.identify_element(px, middle))
        if start is None and "indicator" in element:
            start = px
        if "image" in element:
            return px - start if start is not None else None
    return None


class ColumnWidths:
    """Resize exactly one column, keeping the rest fixed and scrollable.

    Native Treeview drag redistributes widths among stretchable columns. Handle
    separators before those class bindings, leaving normal row/header clicks alone.
    """
    def __init__(self, tree, saved):
        self.tree, self.saved = tree, saved
        display = tuple(tree.cget("displaycolumns"))
        self.data_columns = tuple(tree.cget("columns")) if display == ("#all",) else display
        self.has_tree = "tree" in tuple(str(part) for part in tree.cget("show"))
        self.columns = (("#0",) if self.has_tree else ()) + self.data_columns
        self.manual = bool(saved)
        self.drag = None
        for key in self.columns:
            options = {"stretch": False}
            if key in saved:
                options["width"] = max(int(tree.column(key, "minwidth")), saved[key])
            tree.column(key, **options)
        # Dot-prefixed bind tags must name an existing Tk window. Use a class
        # tag with a non-dot prefix, while retaining the widget's unique name.
        self.tag = "BackUpColumnWidths:" + str(tree)
        tree.bindtags((self.tag, *tree.bindtags()))
        for sequence, handler in (("<Button-1>", self.press), ("<Double-Button-1>", self.press),
                                  ("<B1-Motion>", self.motion), ("<ButtonRelease-1>", self.release)):
            tree.bind_class(self.tag, sequence, handler)
        tree.bind("<Configure>", self.fit, add="+")
        tree.bind("<Destroy>", self.destroy, add="+")

    def fit(self, event):
        if self.manual or self.drag or event.width <= 1:
            return
        others = sum(int(self.tree.column(key, "width")) for key in self.columns if key != "relative")
        minimum = int(self.tree.column("relative", "minwidth"))
        self.tree.column("relative", width=max(minimum, event.width - others - 2))

    def press(self, event):
        if self.tree.identify_region(event.x, event.y) != "separator":
            return
        column = self.tree.identify_column(event.x)
        if not column.startswith("#") or not column[1:].isdigit():
            return
        index = int(column[1:]) - 1
        if column == "#0" and self.has_tree:
            return "break"  # Keep the checkbox/type-icon gutter fixed.
        if not 0 <= index < len(self.data_columns):
            return
        key = self.data_columns[index]
        self.drag = (key, event.x_root, int(self.tree.column(key, "width")))
        return "break"

    def motion(self, event):
        if self.drag is None:
            return
        key, start, original = self.drag
        minimum = int(self.tree.column(key, "minwidth"))
        width = max(minimum, original + event.x_root - start)
        if width != int(self.tree.column(key, "width")):
            self.manual = True
            self.tree.column(key, width=width)
            self.saved.update({column: int(self.tree.column(column, "width")) for column in self.columns})
        return "break"

    def release(self, event):
        if self.drag is not None:
            self.motion(event)
            self.drag = None
            return "break"

    def destroy(self, event):
        if event.widget is self.tree:
            for sequence in ("<Button-1>", "<Double-Button-1>", "<B1-Motion>", "<ButtonRelease-1>"):
                self.tree.unbind_class(self.tag, sequence)


class ExpandedList:
    """A second view of the current scan, never a separate selection or operation."""
    def __init__(self, app):
        self.app = app
        self.window = tk.Toplevel(app.root, bg=th.WHITE)
        self.window.title(f"{T('Failų sąrašas')} • {T(MODE_LABELS[app.mode])}")
        fit_window(self.window, 1200, 760, 850, 480)
        self.window.protocol("WM_DELETE_WINDOW", app.close_expanded_list)
        toolbar = tk.Frame(self.window, bg=th.WHITE)
        toolbar.pack(fill="x", padx=14, pady=12)
        label(toolbar, "Paieška pagal kelią", size=9).pack(side="left", padx=(0, 8))
        self.search = ttk.Entry(toolbar, textvariable=app.search_var)
        self.search.pack(side="left", fill="x", expand=True)
        ttk.Combobox(toolbar, textvariable=app.filter_display_var,
                     values=app.filter_combo.cget("values"), state="readonly", width=20).pack(side="left", padx=8)
        actions = tk.Frame(self.window, bg=th.WHITE)
        actions.pack(fill="x", padx=14, pady=(0, 8))
        self.controls = []
        for title, command in (("Pažymėti rodomus", app.select_visible), ("Nuimti žymas", app.clear_selection),
                               ("Eksportuoti CSV", app.export_differences)):
            widget = button(actions, title, command)
            widget.pack(side="left", padx=(0, 8))
            self.controls.append(widget)
        button(actions, "Failo informacija", self.details).pack(side="right")
        bottom = tk.Frame(self.window, bg=th.WHITE)
        bottom.pack(side="bottom", fill="x", padx=14, pady=10)
        self.summary = label(bottom, anchor="w", size=9, color=th.MUTED)
        self.summary.pack(side="left", fill="x", expand=True)
        button(bottom, "Uždaryti", app.close_expanded_list).pack(side="right")
        holder = tk.Frame(self.window, bg=th.WHITE)
        holder.pack(fill="both", expand=True, padx=14)
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(holder, columns=app.tree.cget("columns"),
                                 displaycolumns=app.tree.cget("displaycolumns"),
                                 show="tree headings", style=app.tree_style(), selectmode="browse")
        for key in ("#0", *app.tree.cget("columns")):
            self.tree.column(key, **{option: app.tree.column(key, option)
                                     for option in ("width", "minwidth", "stretch", "anchor")})
            self.tree.heading(key, text=app.tree.heading(key, "text"), anchor=app.tree.heading(key, "anchor"),
                              command=lambda col=key: app.select_visible() if col in ("#0", "check") else app.sort_rows(col))
        for tag in ("source_only", "modified", "destination_only", "identical", "conflict", "unreadable"):
            self.tree.tag_configure(tag, foreground=app.tree.tag_configure(tag, "foreground"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(holder, command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(holder, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.bind("<Button-1>", self.click)
        self.tree.bind("<space>", self.toggle)
        self.tree.bind("<Return>", self.details)
        self.tree.bind("<Double-1>", self.double_click)
        self.tree.bind("<<TreeviewSelect>>", self.focus_row)
        for sequence in ("<<TreeviewOpen>>", "<<TreeviewClose>>"):
            self.tree.bind(sequence, lambda event: self.window.after_idle(app.sync_collapsed, self.tree))
        self.column_widths = ColumnWidths(self.tree, app.column_widths.setdefault("expanded", {}))
        self.window.bind("<Control-f>", self.focus_search)
        self.window.bind("<Escape>", lambda event: app.close_expanded_list())

    def focus_search(self, event=None):
        self.search.focus_set()
        self.search.selection_range(0, "end")
        return "break"

    def focus_row(self, event=None):
        item = self.tree.focus()
        if item in self.app.row_map:
            self.app.tree.focus(item)
            if self.app.tree.selection() != (item,):
                self.app.tree.selection_set(item)
            self.app.show_detail()

    def click(self, event):
        item = self.tree.identify_row(event.y)
        if checkbox_hit(self.tree, event, self.app.checkbox_inset(self.tree, item)):
            self.app.toggle_row(item)

    def toggle(self, event=None):
        self.app.toggle_row(self.tree.focus())
        return "break"

    def double_click(self, event):
        item = self.tree.identify_row(event.y)
        if not checkbox_hit(self.tree, event, self.app.checkbox_inset(self.tree, item)):
            self.app.toggle_row(item)
        return "break"

    def details(self, event=None):
        self.focus_row()
        if self.tree.focus() in self.app.row_map:
            self.app.detail_popup()
        return "break"

    def refresh(self):
        focused = self.tree.focus() or self.app.tree.focus()
        offset = self.tree.yview()[0] if self.tree.get_children() else 0
        horizontal_offset = self.tree.xview()[0]
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        source = self.app.tree
        self.tree.configure(style=self.app.tree_style())
        self.tree.column("#0", width=source.column("#0", "width"))

        def copy(parent):
            # Same rows and folder hierarchy (and open state) as the main list.
            for item in source.get_children(parent):
                self.tree.insert(parent, "end", iid=item, values=source.item(item, "values"),
                                 image=source.item(item, "image"), tags=source.item(item, "tags"),
                                 open=bool(source.item(item, "open")))
                copy(item)
        copy("")
        if focused in self.app.row_map:
            self.tree.focus(focused)
            self.tree.selection_set(focused)
        self.tree.yview_moveto(offset)
        self.tree.xview_moveto(horizontal_offset)
        self.summary.configure(text=self.app.table_count.cget("text") + "  |  " + self.app.selection_label.cget("text"))
        for control in self.controls:
            control.configure(state="disabled" if self.app.busy else "normal")


class FileListMixin:
    """Rendering, sorting, tree view and selection of the comparison rows (BackupApp part)."""

    def tree_style(self):
        return "FilesTree.Treeview" if self.view_mode == "tree" else "Files.Treeview"

    def view_button_text(self):
        return "☰ Sąrašo rodinys" if self.view_mode == "tree" else "▸ Medžio rodinys"

    def toggle_view(self):
        self.view_mode = "list" if self.view_mode == "tree" else "tree"
        self.view_button.configure(text=T(self.view_button_text()))
        self.tree.configure(style=self.tree_style())
        self.render_rows()

    def tree_indent(self):
        value = ttk.Style(self.root).lookup("Treeview", "indent") or 20
        try:
            return max(1, int(self.tree.winfo_fpixels(value)))
        except tk.TclError:
            return S(20)

    def checkbox_inset(self, tree, item):
        """Width of the expand arrow in front of the checkbox in the tree view."""
        if self.view_mode != "tree" or not item:
            return 0
        if self.tree_inset is None:
            self.tree_inset = indicator_width(tree, item)
        return self.tree_inset if self.tree_inset is not None else S(16)

    def row_display(self, row, name=None, mark=None, container=False):
        """Treeview options for one comparison row (shared by both views)."""
        overwrite = self.overwrite_var.get()
        if mark is None:
            possible = eligible(row, self.mode, overwrite) and not self.comparison.blocked
            mark = "☑" if row.relative in self.selected else "☐" if possible else "—"
        if name is None:
            name = row.relative + (" /" if row.kind == "directory" else "")
        if container:
            # A folder shown only because matching items are inside it.
            return {"image": self.file_icons.get(row.relative, "directory", mark),
                    "values": (mark, name, "", "", "", ""), "tags": ("container",)}
        def size(info):
            return T("Aplankas") if info and info.kind == "directory" else format_size(info.size if info else None)
        status_text = T(STATUS_LABELS[row.status])
        if row.status == "modified" and row.destination.mtime_ns > row.source.mtime_ns:
            status_text = T("Kopija naujesnė")
        return {"image": self.file_icons.get(row.relative, row.kind, mark),
                "values": (mark, name, status_text, size(row.source), size(row.destination),
                           T(action_label(row, self.mode, overwrite))),
                "tags": (row.status,)}

    def insert_tree_rows(self):
        """Group the visible rows under their folders; folders show the visible count."""
        comparison, overwrite = self.comparison, self.overwrite_var.get()
        by_name = {row.relative: row for row in comparison.rows}
        visible = {row.relative for row in self.visible_rows}
        eligible_below, selected_below, shown_below = {}, {}, {}
        if not comparison.blocked:
            for row in comparison.rows:
                if eligible(row, self.mode, overwrite):
                    chosen = row.relative in self.selected
                    for parent in parent_paths(row.relative):
                        eligible_below[parent] = eligible_below.get(parent, 0) + 1
                        if chosen:
                            selected_below[parent] = selected_below.get(parent, 0) + 1
        for name in visible:
            for parent in parent_paths(name):
                shown_below[parent] = shown_below.get(parent, 0) + 1
        inserted, depth = set(), 0
        self.tree_dirs = []

        def folder_mark(path):
            total, chosen = eligible_below.get(path, 0), selected_below.get(path, 0)
            return "—" if not total else "☑" if chosen == total else "▣" if chosen else "☐"

        def add(path):
            nonlocal depth
            if path in inserted:
                return
            parent, _, base = path.rpartition("/")
            if parent:
                add(parent)
            row = by_name.get(path)
            folder = row is None or row.kind == "directory"
            name = base + (" /" if folder else "") + (f"  ({shown_below[path]})" if shown_below.get(path) else "")
            own = row is not None and eligible(row, self.mode, overwrite) and not comparison.blocked
            mark = folder_mark(path) if folder and not own else None
            if row is None:
                options = {"image": self.file_icons.get(path, "directory", mark),
                           "values": (mark, name, "", "", "", ""), "tags": ("container",)}
            else:
                options = self.row_display(row, name=name, mark=mark, container=path not in visible)
                self.row_map[path] = row
            self.tree.insert(parent, "end", iid=path, open=path not in self.collapsed, **options)
            inserted.add(path)
            if shown_below.get(path):
                self.tree_dirs.append(path)
            depth = max(depth, path.count("/"))

        for row in self.visible_rows:
            add(row.relative)
        # Indentation grows with depth; keep the arrow, checkbox and icon visible.
        indent = self.tree_indent()
        self.tree.column("#0", width=S(72) + indent * min(depth, 16) + max(indent, self.tree_inset or 0, S(20)))

    def sync_collapsed(self, source):
        """Remember folders closed in either view and mirror them in the other."""
        if self.view_mode != "tree" or not source.winfo_exists():
            return
        known = [path for path in self.tree_dirs if source.exists(path)]
        self.collapsed = (self.collapsed - set(known)) | {path for path in known if not source.item(path, "open")}
        expanded = getattr(self, "expanded_list", None)
        for tree in (self.tree, expanded.tree if expanded else None):
            if tree is None or tree is source or not tree.winfo_exists():
                continue
            for path in known:
                if tree.exists(path):
                    tree.item(path, open=path not in self.collapsed)

    def set_all_folders_open(self, opened):
        if opened:
            self.collapsed -= set(self.tree_dirs)
        else:
            self.collapsed |= set(self.tree_dirs)
        self.render_rows()

    def render_rows(self):
        if self.page not in MODE_LABELS or not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        focused = self.tree.focus()
        offset = self.tree.yview()[0] if self.tree.get_children() else 0
        horizontal_offset = self.tree.xview()[0]
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        self.row_map = {}
        self.visible_rows = []
        if self.comparison:
            chosen_filter = self.filter_var.get()
            query = self.search_var.get().strip().casefold()
            wanted = {"Nauji šaltinyje": "source_only", "Pakeisti": "modified", "Tik kopijoje": "destination_only",
                      "Vienodi": "identical", "Konfliktai": "conflict", "Skaitymo problemos": "unreadable"}.get(chosen_filter)
            for row in self.comparison.rows:
                if query and query not in row.relative.casefold():
                    continue
                if wanted and row.status != wanted:
                    continue
                if chosen_filter == "Visi skirtumai" and row.status == "identical":
                    continue
                if chosen_filter == "Pažymėti" and row.relative not in self.selected:
                    continue
                if row.kind == "directory" and row.status == "identical":
                    continue
                self.visible_rows.append(row)
            def sort_key(row):
                if self.sort_column == "status":
                    return T(STATUS_LABELS[row.status])
                if self.sort_column in ("source", "destination"):
                    value = getattr(row, self.sort_column)
                    return value.size if value else -1
                if self.sort_column == "action":
                    return T(action_label(row, self.mode, self.overwrite_var.get()))
                return row.relative.casefold()
            self.visible_rows.sort(key=sort_key, reverse=self.sort_reverse)
            if self.view_mode == "tree":
                self.insert_tree_rows()
            else:
                self.tree_dirs = []
                self.tree.column("#0", width=S(72))
                for row in self.visible_rows:
                    self.row_map[row.relative] = row
                    self.tree.insert("", "end", iid=row.relative, **self.row_display(row))
            if focused in self.row_map:
                self.tree.focus(focused)
                self.tree.selection_set(focused)
            self.tree.yview_moveto(offset)
            self.tree.xview_moveto(horizontal_offset)
        self.table_count.configure(text=T(f"Rodoma: {len(self.visible_rows)}  ·  Pažymėta: {len(self.selected)}  ·  Dydžiai nurodyti failams"))
        self.refresh_selection()
        expanded = getattr(self, "expanded_list", None)
        if expanded:
            expanded.refresh()

    def sort_rows(self, column):
        self.sort_reverse = not self.sort_reverse if self.sort_column == column else False
        self.sort_column = column
        self.render_rows()

    def close_expanded_list(self):
        expanded = getattr(self, "expanded_list", None)
        self.expanded_list = None
        if expanded:
            expanded.window.destroy()

    def open_expanded_list(self):
        if getattr(self, "expanded_list", None):
            self.expanded_list.window.lift()
            self.expanded_list.window.focus_set()
        else:
            self.expanded_list = ExpandedList(self)
            self.expanded_list.refresh()

    def toggle_row(self, item):
        if self.busy or not self.comparison or self.comparison.blocked:
            return
        row = self.row_map.get(item)
        if not row:
            return
        overwrite = self.overwrite_var.get()
        own = eligible(row, self.mode, overwrite)
        if not own and row.kind != "directory":
            return
        targets = [row] if own else []
        if row.kind == "directory":
            # A folder toggles its eligible contents, also when the folder itself
            # needs no action (tree view containers, identical folders).
            targets += [child for child in self.comparison.rows if child.relative.startswith(row.relative + "/")
                        and eligible(child, self.mode, overwrite)]
        if not targets:
            return
        remove = row.relative in self.selected if own else all(target.relative in self.selected for target in targets)
        for target in targets:
            if remove:
                self.selected.discard(target.relative)
            else:
                self.selected.add(target.relative)
        self.render_rows()

    def tree_click(self, event):
        item = self.tree.identify_row(event.y)
        if checkbox_hit(self.tree, event, self.checkbox_inset(self.tree, item)):
            self.toggle_row(item)

    def tree_double_click(self, event):
        item = self.tree.identify_row(event.y)
        if not checkbox_hit(self.tree, event, self.checkbox_inset(self.tree, item)):
            self.toggle_row(item)
        return "break"

    def tree_space(self, event):
        self.toggle_row(self.tree.focus())
        return "break"

    def select_visible(self):
        if not self.busy and self.comparison and not self.comparison.blocked:
            self.selected.update(row.relative for row in self.visible_rows if eligible(row, self.mode, self.overwrite_var.get()))
            self.render_rows()

    def clear_selection(self):
        if not self.busy:
            self.selected.clear()
            self.render_rows()

    def restore_mode_changed(self):
        if self.comparison and self.mode == "restore" and not self.busy:
            self.selected = {row.relative for row in self.comparison.rows if recommended(row, self.mode, self.overwrite_var.get())}
            self.render_rows()

    def selected_rows(self):
        return [row for row in self.comparison.rows if row.relative in self.selected] if self.comparison else []

    def refresh_selection(self):
        rows = self.selected_rows()
        total = sum((row.destination if self.mode in ("restore", "cleanup") else row.source).size for row in rows)
        overwrite_count = sum(row.status == "modified" for row in rows)
        self.selection_label.configure(text=T(f"Pasirinkta: {len(rows)}  ·  {format_size(total)}" +
                                       (f"  ·  Perrašoma: {overwrite_count}" if overwrite_count else "")))
        title = {"sync": "Kopijuoti pasirinktus", "restore": "Atkurti pasirinktus", "cleanup": "Archyvuoti pasirinktus"}[self.mode]
        self.execute_button.configure(text=f"{T(title)} ({len(rows)})", state="normal" if rows and not self.busy and not self.comparison.blocked else "disabled")

    def show_detail(self, event=None):
        row = self.row_map.get(self.tree.focus())
        if not row:
            self.detail_var.set("Pažymėkite eilutę – čia matysite failo informaciją ir veiksmo paaiškinimą.")
            return
        def info(value):
            return f"{format_size(value.size)} · {format_date(value.mtime_ns)}" if value else T("nėra")
        explanation = T(action_label(row, self.mode, self.overwrite_var.get()))
        if row.problem:
            explanation += " · " + T(row.problem)
        if row.status == "conflict":
            explanation = T("Vienoje pusėje failas, kitoje aplankas. Sutvarkykite konfliktą ir tikrinkite iš naujo.")
        elif row.status == "modified" and row.destination.mtime_ns > row.source.mtime_ns:
            explanation += T(". Kopija naujesnė – prieš perrašydami patikrinkite, kurios versijos reikia.")
        self.detail_var.set(f"{row.relative}\nŠaltinis: {info(row.source)}  |  Kopija: {info(row.destination)}  ·  {explanation}")

    def context_menu(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.tree.focus(item)
        self.tree.selection_set(item)
        menu = tk.Menu(self.root, tearoff=0)
        for text, root in (("Atverti šaltinio aplanką", self.comparison.source), ("Atverti kopijos aplanką", self.comparison.destination)):
            target = root / item
            target = target if target.is_dir() else target.parent
            menu.add_command(label=T(text), command=lambda path=target: self.open_path(path))
        menu.add_separator()
        menu.add_command(label=T("Failo informacija"), command=self.detail_popup)
        menu.add_command(label=T("Pažymėti / nuimti žymą"), command=lambda: self.toggle_row(item))
        if self.view_mode == "tree":
            menu.add_separator()
            menu.add_command(label=T("Išskleisti visus aplankus"), command=lambda: self.set_all_folders_open(True))
            menu.add_command(label=T("Suskleisti visus aplankus"), command=lambda: self.set_all_folders_open(False))
        menu.tk_popup(event.x_root, event.y_root)

    def focus_search(self, event=None):
        if self.page in MODE_LABELS:
            self.search_entry.focus_set()
            self.search_entry.selection_range(0, "end")
        return "break"

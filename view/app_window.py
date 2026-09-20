"""
AppWindow — top-level Qt shell. Hosts two permanent tabs — the
Kernstruktur-Editor (C-03.1, "the main diagram") and the Type-Register
(C-01.2, Types independently of any Space) — plus one dynamically managed
Schema-Editor tab (C-03.2) per open Space; shared menu, toolbar and
statusbar. Not every tab is a diagram: the Type-Register tab has no canvas,
so the zoom/snap/delete routing below asks for one instead of assuming it. Does NOT know
about the model — tab *lifecycle* (which Space gets a tab, when) is
AppController's job; this class only knows how to add/remove/rename/focus
tabs and how to route the shared toolbar to whichever tab is active.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from PyQt6.QtWidgets import (
    QMainWindow, QStatusBar, QLabel, QFileDialog, QMessageBox,
    QComboBox, QTabWidget, QTabBar,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui  import QAction, QKeySequence


class AppWindow(QMainWindow):

    space_tab_close_requested = pyqtSignal(str)   # space_id

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Schema Editor – New Project")
        self.setMinimumSize(900, 620)
        self.resize(1380, 860)

        self._tab_space_ids: List[Optional[str]] = []   # parallel to _tabs indices
        self._space_tab_index: Dict[str, int] = {}
        self._snap_enabled_default = False
        self._grid_size_default    = 20

        self._build_ui()
        self._build_menu()
        self._build_toolbar()
        self._build_statusbar()

    # ── UI construction ───────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._tabs = QTabWidget()
        self._tabs.setTabsClosable(True)
        self._tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self._tabs.currentChanged.connect(self._on_current_changed)
        self.setCentralWidget(self._tabs)

    def _build_menu(self) -> None:
        mb = self.menuBar()

        file_menu = mb.addMenu("&File")
        self.act_new       = self._action("&New",         QKeySequence.StandardKey.New)
        self.act_open      = self._action("&Open…",       QKeySequence.StandardKey.Open)
        self.act_save      = self._action("&Save",        QKeySequence.StandardKey.Save)
        self.act_save_as   = self._action("Save &As…",    QKeySequence.StandardKey.SaveAs)
        self.act_export    = self._action("Export as &PNG…")
        act_quit           = self._action("&Quit",        QKeySequence.StandardKey.Quit)
        act_quit.triggered.connect(self.close)
        for a in (self.act_new, self.act_open, self.act_save,
                  self.act_save_as, None, self.act_export, None, act_quit):
            file_menu.addSeparator() if a is None else file_menu.addAction(a)

        edit_menu = mb.addMenu("&Edit")
        self.act_undo   = self._action("&Undo",   QKeySequence.StandardKey.Undo)
        self.act_redo   = self._action("&Redo",   QKeySequence.StandardKey.Redo)
        self.act_delete = self._action("&Delete", QKeySequence("Delete"))
        self.act_undo.setEnabled(False)
        self.act_redo.setEnabled(False)
        self.act_delete.triggered.connect(self._delete_on_active_pane)
        for a in (self.act_undo, self.act_redo, None, self.act_delete):
            edit_menu.addSeparator() if a is None else edit_menu.addAction(a)

        view_menu = mb.addMenu("&View")
        self.act_zoom_in    = self._action("Zoom &In",     QKeySequence.StandardKey.ZoomIn)
        self.act_zoom_out   = self._action("Zoom &Out",    QKeySequence.StandardKey.ZoomOut)
        self.act_zoom_fit   = self._action("Zoom to &Fit", QKeySequence("Ctrl+0"))
        self.act_zoom_reset = self._action("&Reset Zoom",  QKeySequence("Ctrl+1"))
        self.act_snap_grid  = self._action("&Snap to Grid", QKeySequence("Ctrl+G"),
                                           checkable=True)
        self.act_zoom_in.triggered.connect(lambda: self._on_active_canvas(
            lambda c: c.scale(1.2, 1.2)))
        self.act_zoom_out.triggered.connect(lambda: self._on_active_canvas(
            lambda c: c.scale(1 / 1.2, 1 / 1.2)))
        self.act_zoom_fit.triggered.connect(lambda: self._on_active_canvas(
            lambda c: c.zoom_to_fit()))
        self.act_zoom_reset.triggered.connect(lambda: self._on_active_canvas(
            lambda c: c.zoom_reset()))
        self.act_snap_grid.toggled.connect(self._on_snap_toggled)
        for a in (self.act_zoom_in, self.act_zoom_out,
                  None, self.act_zoom_fit, self.act_zoom_reset,
                  None, self.act_snap_grid):
            view_menu.addSeparator() if a is None else view_menu.addAction(a)

        help_menu = mb.addMenu("&Help")
        act_about = self._action("&About")
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)

    def _build_toolbar(self) -> None:
        from PyQt6.QtWidgets import QToolBar
        tb = QToolBar("Tools")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        tb.addAction(self.act_undo)
        tb.addAction(self.act_redo)
        tb.addSeparator()
        tb.addAction(self.act_zoom_fit)
        tb.addSeparator()
        tb.addAction(self.act_snap_grid)

        self._grid_size_combo = QComboBox()
        self._grid_size_combo.setToolTip("Grid size (px)")
        for size in (10, 20, 40):
            self._grid_size_combo.addItem(f"{size} px", size)
        self._grid_size_combo.setCurrentIndex(1)
        self._grid_size_combo.setFixedWidth(68)
        self._grid_size_combo.currentIndexChanged.connect(self._on_grid_size_changed)
        tb.addWidget(self._grid_size_combo)

    def _build_statusbar(self) -> None:
        sb = QStatusBar()
        self.setStatusBar(sb)
        self._lbl_status = QLabel("Ready")
        sb.addWidget(self._lbl_status)

    # ── Tab management (AppController-facing) ──────────────────────────

    def add_kernstruktur_tab(self, pane) -> None:
        self._tabs.addTab(pane, "Kernstruktur")
        self._tab_space_ids.append(None)
        self._tabs.tabBar().setTabButton(0, QTabBar.ButtonPosition.RightSide, None)

    def add_type_register_tab(self, pane) -> None:
        """Permanent tab 1, added before any Space tab exists, so the
        index bookkeeping below stays a plain append."""
        index = self._tabs.addTab(pane, "Type-Register")
        self._tab_space_ids.append(None)
        self._tabs.tabBar().setTabButton(
            index, QTabBar.ButtonPosition.RightSide, None)

    def add_space_tab(self, space_id: str, title: str, pane) -> int:
        index = self._tabs.addTab(pane, title)
        self._tab_space_ids.append(space_id)
        self._space_tab_index[space_id] = index
        self._tabs.setCurrentIndex(index)
        return index

    def remove_space_tab(self, space_id: str) -> None:
        index = self._space_tab_index.pop(space_id, None)
        if index is None:
            return
        self._tabs.removeTab(index)
        self._tab_space_ids.pop(index)
        self._reindex_tabs_after_removal(index)

    def rename_space_tab(self, space_id: str, new_title: str) -> None:
        index = self._space_tab_index.get(space_id)
        if index is not None:
            self._tabs.setTabText(index, new_title)

    def focus_space_tab(self, space_id: str) -> None:
        index = self._space_tab_index.get(space_id)
        if index is not None:
            self._tabs.setCurrentIndex(index)

    def is_space_tab_open(self, space_id: str) -> bool:
        return space_id in self._space_tab_index

    def _reindex_tabs_after_removal(self, removed_index: int) -> None:
        for sid, idx in list(self._space_tab_index.items()):
            if idx > removed_index:
                self._space_tab_index[sid] = idx - 1

    def _on_tab_close_requested(self, index: int) -> None:
        if 0 <= index < len(self._tab_space_ids):
            space_id = self._tab_space_ids[index]
            if space_id is not None:
                self.space_tab_close_requested.emit(space_id)

    # ── Active-pane routing ─────────────────────────────────────────────

    @property
    def active_pane(self):
        return self._tabs.currentWidget()

    @property
    def kernstruktur_pane(self):
        return self._tabs.widget(0)

    @staticmethod
    def _canvas_of(pane):
        """Not every tab is a diagram — the Type-Register tab has no canvas,
        so zoom, snap and grid size simply do not apply there."""
        return getattr(pane, "canvas", None) if pane is not None else None

    def _on_active_canvas(self, fn) -> None:
        canvas = self._canvas_of(self.active_pane)
        if canvas is not None:
            fn(canvas)

    def _delete_on_active_pane(self) -> None:
        pane = self.active_pane
        if pane is None:
            return
        own_delete = getattr(pane, "delete_requested", None)
        if own_delete is not None:
            own_delete.emit()      # non-diagram tab handles Del itself
            return
        canvas = self._canvas_of(pane)
        if canvas is not None:
            canvas.delete_requested.emit()

    def _on_current_changed(self, _index: int) -> None:
        canvas = self._canvas_of(self.active_pane)
        has_canvas = canvas is not None
        for act in (self.act_zoom_in, self.act_zoom_out, self.act_zoom_fit,
                    self.act_zoom_reset, self.act_snap_grid):
            act.setEnabled(has_canvas)
        self._grid_size_combo.setEnabled(has_canvas)
        if not has_canvas:
            return
        self.act_snap_grid.blockSignals(True)
        self.act_snap_grid.setChecked(canvas.snap_enabled)
        self.act_snap_grid.blockSignals(False)

    def _on_snap_toggled(self, enabled: bool) -> None:
        canvas = self._canvas_of(self.active_pane)
        if canvas is None:
            return
        canvas.set_snap(enabled, self.selected_grid_size)
        self.set_status(
            f"Snap to grid {'on' if enabled else 'off'}"
            + (f" ({self.selected_grid_size} px)" if enabled else "")
        )

    def _on_grid_size_changed(self, _index: int) -> None:
        canvas = self._canvas_of(self.active_pane)
        if canvas is not None and self.act_snap_grid.isChecked():
            canvas.set_snap(True, self.selected_grid_size)
            self.set_status(f"Grid size: {self.selected_grid_size} px")

    # ── Controller-facing helpers ─────────────────────────────────────

    @property
    def selected_grid_size(self) -> int:
        return self._grid_size_combo.currentData()

    def set_undo_redo_state(self, can_undo: bool, can_redo: bool,
                            undo_text: str = "", redo_text: str = "") -> None:
        self.act_undo.setEnabled(can_undo)
        self.act_redo.setEnabled(can_redo)
        self.act_undo.setText(f"Undo: {undo_text}" if undo_text else "Undo")
        self.act_redo.setText(f"Redo: {redo_text}" if redo_text else "Redo")

    def set_status(self, msg: str) -> None:
        self._lbl_status.setText(msg)

    def ask_save_before_close(self) -> str:
        btn = QMessageBox.question(
            self, "Unsaved Changes",
            "Save changes before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )
        return {
            QMessageBox.StandardButton.Save:    "save",
            QMessageBox.StandardButton.Discard: "discard",
        }.get(btn, "cancel")

    def get_save_path(self) -> Optional[str]:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Schema Project", "",
            "Schema-Register (*.schema-register.yaml);;All Files (*)")
        return path or None

    def get_open_path(self) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Schema Project", "",
            "Schema-Register (*.schema-register.yaml);;All Files (*)")
        return path or None

    def get_export_path(self) -> Optional[str]:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export as PNG", "", "PNG Images (*.png);;All Files (*)")
        return path or None

    # ── Internal ──────────────────────────────────────────────────────

    @staticmethod
    def _action(text: str, shortcut=None, *,
                checkable=False, checked=False) -> QAction:
        a = QAction(text)
        if shortcut:
            a.setShortcut(shortcut)
        if checkable:
            a.setCheckable(True)
            a.setChecked(checked)
        return a

    def _show_about(self) -> None:
        QMessageBox.about(
            self, "About Schema Editor",
            "<h3>Schema Editor</h3>"
            "<p>Kernstruktur-Editor (C-03.1) and Raumschema-Editor (C-03.2) "
            "for the data-core Schema-Register and Type-Register, built with PyQt6.</p>"
            "<hr>"
            "<b>Tabs:</b> Kernstruktur (Spaces/Relations, always open) · "
            "Type-Register (Types independently of Spaces, always open) · "
            "one Schema-Editor tab per Space<br><br>"
            "<b>Keyboard shortcuts</b><br>"
            "<table>"
            "<tr><td><b>Del</b></td><td>Delete selected (active tab)</td></tr>"
            "<tr><td><b>Ctrl+Z/Y</b></td><td>Undo / Redo</td></tr>"
            "<tr><td><b>Double-click a Space</b></td><td>Open/reopen its Schema-Editor tab</td></tr>"
            "</table>",
        )

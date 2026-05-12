"""
MainWindow — top-level Qt window.

Owns the menu bar, toolbar, canvas and properties panel.
Does NOT know about the model; all logic lives in the controller.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QToolBar,
    QStatusBar, QSplitter, QLabel, QFileDialog, QMessageBox,
    QComboBox, QToolButton, QFrame, QSizePolicy,
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui  import QAction, QKeySequence, QFont

from view.canvas           import ERDCanvas, ToolMode
from view.properties_panel import PropertiesPanel


class MainWindow(QMainWindow):
    """Shell that wires together the canvas and the properties panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ERD Editor – New Diagram")
        self.setMinimumSize(900, 620)
        self.resize(1380, 860)
        self._build_ui()
        self._build_menu()
        self._build_toolbar()
        self._build_toolbox()
        self._build_statusbar()

    # ── UI construction ───────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Left toolbox placeholder — filled by _build_toolbox()
        self._toolbox_widget = QFrame()
        self._toolbox_widget.setFrameShape(QFrame.Shape.StyledPanel)
        self._toolbox_widget.setFixedWidth(80)
        self._toolbox_widget.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        layout.addWidget(self._toolbox_widget)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self._splitter)

        self.canvas     = ERDCanvas()
        self.properties = PropertiesPanel()

        self._splitter.addWidget(self.canvas)
        self._splitter.addWidget(self.properties)
        self._splitter.setSizes([1080, 300])
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 0)

    def _build_menu(self) -> None:
        mb = self.menuBar()

        # File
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

        # Edit
        edit_menu = mb.addMenu("&Edit")
        self.act_undo   = self._action("&Undo",   QKeySequence.StandardKey.Undo)
        self.act_redo   = self._action("&Redo",   QKeySequence.StandardKey.Redo)
        self.act_delete = self._action("&Delete", QKeySequence("Delete"))
        self.act_undo.setEnabled(False)
        self.act_redo.setEnabled(False)
        for a in (self.act_undo, self.act_redo, None, self.act_delete):
            edit_menu.addSeparator() if a is None else edit_menu.addAction(a)

        # View
        view_menu = mb.addMenu("&View")
        self.act_zoom_in    = self._action("Zoom &In",     QKeySequence.StandardKey.ZoomIn)
        self.act_zoom_out   = self._action("Zoom &Out",    QKeySequence.StandardKey.ZoomOut)
        self.act_zoom_fit   = self._action("Zoom to &Fit", QKeySequence("Ctrl+0"))
        self.act_zoom_reset = self._action("&Reset Zoom",  QKeySequence("Ctrl+1"))
        self.act_snap_grid  = self._action("&Snap to Grid", QKeySequence("Ctrl+G"),
                                           checkable=True)
        for a in (self.act_zoom_in, self.act_zoom_out,
                  None, self.act_zoom_fit, self.act_zoom_reset,
                  None, self.act_snap_grid):
            view_menu.addSeparator() if a is None else view_menu.addAction(a)

        # Help
        help_menu = mb.addMenu("&Help")
        act_about = self._action("&About")
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Tools")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        # Keyboard shortcuts for tool modes (actions without toolbar buttons)
        self.act_tool_select = self._action("Select",           shortcut="S",
                                            checkable=True, checked=True)
        self.act_tool_entity = self._action("Add Entity",       shortcut="E",
                                            checkable=True)
        self.act_tool_rel    = self._action("Add Relationship",  shortcut="R",
                                            checkable=True)
        # Add to window (not toolbar) so shortcuts still work
        for a in (self.act_tool_select, self.act_tool_entity, self.act_tool_rel):
            self.addAction(a)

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
        self._grid_size_combo.setCurrentIndex(1)   # default: 20 px
        self._grid_size_combo.setFixedWidth(68)
        tb.addWidget(self._grid_size_combo)

        # Wire keyboard shortcut toggles
        self.act_tool_select.triggered.connect(
            lambda: self._activate_tool(ToolMode.SELECT))
        self.act_tool_entity.triggered.connect(
            lambda: self._activate_tool(ToolMode.ADD_ENTITY))
        self.act_tool_rel.triggered.connect(
            lambda: self._activate_tool(ToolMode.ADD_RELATIONSHIP))

    def _build_toolbox(self) -> None:
        """Populate the left toolbox panel with tool-mode buttons."""
        layout = QVBoxLayout(self._toolbox_widget)
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        _STYLE_BASE = """
            QToolButton {
                border: 1px solid #aaa;
                border-radius: 6px;
                padding: 6px 2px;
                background: #f5f5f5;
                font-size: 11px;
            }
            QToolButton:hover { background: #dde8ff; border-color: #6699cc; }
            QToolButton:checked {
                background: #4477cc;
                color: white;
                border-color: #2255aa;
            }
        """

        def _make_btn(label: str, tooltip: str) -> QToolButton:
            btn = QToolButton()
            btn.setText(label)
            btn.setToolTip(tooltip)
            btn.setCheckable(True)
            btn.setFixedSize(QSize(72, 56))
            btn.setStyleSheet(_STYLE_BASE)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            return btn

        self._tb_select = _make_btn("Select\n[S]",
            "Select / Move (S)\nDrag entities; rubber-band to multi-select.")
        self._tb_entity = _make_btn("Add\nEntity\n[E]",
            "Add Entity (E)\nClick on the canvas to place a new entity.")
        self._tb_rel    = _make_btn("Add\nRelation\n[R]",
            "Add Relationship (R)\nClick source entity, then target entity.")

        self._tb_select.setChecked(True)

        layout.addWidget(self._tb_select)
        layout.addWidget(self._tb_entity)
        layout.addWidget(self._tb_rel)
        layout.addStretch()

        self._tb_select.clicked.connect(lambda: self._activate_tool(ToolMode.SELECT))
        self._tb_entity.clicked.connect(lambda: self._activate_tool(ToolMode.ADD_ENTITY))
        self._tb_rel.clicked.connect(lambda: self._activate_tool(ToolMode.ADD_RELATIONSHIP))

    def _build_statusbar(self) -> None:
        sb = QStatusBar()
        self.setStatusBar(sb)
        self._lbl_status   = QLabel("Ready")
        self._lbl_entities = QLabel("Entities: 0")
        self._lbl_rels     = QLabel("Relationships: 0")
        sb.addWidget(self._lbl_status)
        sb.addPermanentWidget(self._lbl_entities)
        sb.addPermanentWidget(self._lbl_rels)

    # ── Controller-facing helpers ─────────────────────────────────────

    def activate_tool(self, mode: ToolMode) -> None:
        """Called by the controller to switch the active tool."""
        self._activate_tool(mode)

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

    def update_counts(self, entities: int, rels: int) -> None:
        self._lbl_entities.setText(f"Entities: {entities}")
        self._lbl_rels.setText(f"Relationships: {rels}")

    def ask_save_before_close(self) -> str:
        """Returns 'save', 'discard', or 'cancel'."""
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

    def get_save_path(self, suffix: str = "erd") -> Optional[str]:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Diagram", "",
            f"ERD Files (*.{suffix});;All Files (*)")
        return path or None

    def get_open_path(self, suffix: str = "erd") -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Diagram", "",
            f"ERD Files (*.{suffix});;All Files (*)")
        return path or None

    def get_export_path(self) -> Optional[str]:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export as PNG", "", "PNG Images (*.png);;All Files (*)")
        return path or None

    # ── Internal ─────────────────────────────────────────────────────

    def _activate_tool(self, mode: ToolMode) -> None:
        self.act_tool_select.setChecked(mode == ToolMode.SELECT)
        self.act_tool_entity.setChecked(mode == ToolMode.ADD_ENTITY)
        self.act_tool_rel.setChecked(mode == ToolMode.ADD_RELATIONSHIP)
        self._tb_select.setChecked(mode == ToolMode.SELECT)
        self._tb_entity.setChecked(mode == ToolMode.ADD_ENTITY)
        self._tb_rel.setChecked(mode == ToolMode.ADD_RELATIONSHIP)
        self.canvas.set_tool_mode(mode)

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
            self, "About ERD Editor",
            "<h3>ERD Editor</h3>"
            "<p>Interactive Entity-Relationship Diagram editor built with PyQt6.</p>"
            "<hr>"
            "<b>Keyboard shortcuts</b><br>"
            "<table>"
            "<tr><td><b>S</b></td><td>Select / move tool</td></tr>"
            "<tr><td><b>E</b></td><td>Add entity (click to place)</td></tr>"
            "<tr><td><b>R</b></td><td>Add relationship (click source, then target)</td></tr>"
            "<tr><td><b>Del</b></td><td>Delete selected items</td></tr>"
            "<tr><td><b>Esc</b></td><td>Cancel / deselect</td></tr>"
            "<tr><td><b>Scroll</b></td><td>Zoom in / out</td></tr>"
            "<tr><td><b>Ctrl+Z/Y</b></td><td>Undo / Redo</td></tr>"
            "</table>",
        )

"""
TypeRegisterPane — permanent tab for the Type-Register (C-01.2).

Rev. 2 makes the Type the space-independent Bauplan (§4.1/M-9, DM-2: the
Type-Register carries no space information at all), but §5 routes every
Type gesture through a Space's Raumschema tab (RS-1..RS-3). This pane
closes that gap: Types can be defined, described, given Fields and deleted
here without any Space being open — instantiating them into a Space stays
RS-1's job.

Pure View (ADR-001/§3.3): it holds no model reference, emits intent only,
and is fed plain rows by TypeRegisterController.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from typing import Callable, List, Optional

from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QTextEdit,
    QListWidget, QListWidgetItem, QPushButton, QComboBox, QCheckBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QGroupBox, QSplitter,
    QFrame,
)
from PyQt6.QtCore import QEvent, QItemSelectionModel, Qt, pyqtSignal
from PyQt6.QtGui  import QFont, QKeySequence

from model.schema.elements import DataType, Field, TypeDefinition

DATA_TYPES = [dt.value for dt in DataType]


@dataclass
class TypeRow:
    """One Type as this pane needs to show it — assembled by the controller
    so the pane never reaches into the model."""
    type_id:     str
    name:        str
    field_count: int
    space_names: List[str] = dc_field(default_factory=list)
    sidecar:     bool      = False


class TypeRegisterPane(QWidget):
    """Tab 1 — the Type-Register, independent of any Space."""

    # ── Signals to controller ────────────────────────────────────────
    type_create_requested     = pyqtSignal()
    type_selected             = pyqtSignal(str)              # type_id
    type_delete_requested     = pyqtSignal(str)              # type_id
    type_name_changed         = pyqtSignal(str, str)         # type_id, name
    type_description_changed  = pyqtSignal(str, str)         # type_id, description
    type_sidecar_changed      = pyqtSignal(str, bool)        # type_id, is_sidecar
    field_added               = pyqtSignal(str)              # type_id
    field_removed             = pyqtSignal(str, str)         # type_id, field_id
    field_changed             = pyqtSignal(str, str, str, str, str, bool)
    field_moved               = pyqtSignal(str, int, int)    # type_id, from, to
    fields_copy_requested     = pyqtSignal(str, list)        # type_id, [field_id]
    fields_paste_requested    = pyqtSignal(str)              # target type_id
    # `Del` on this tab, routed by AppWindow like on the diagram tabs
    delete_requested          = pyqtSignal()

    def __init__(self, status_callback: Optional[Callable[[str], None]] = None,
                 parent=None):
        super().__init__(parent)
        self._status_callback = status_callback or (lambda msg: None)
        self._type: Optional[TypeDefinition] = None
        self._rows: List[TypeRow] = []
        self._clipboard_count = 0     # fields the controller holds for Paste
        self._updating = False
        self._build_ui()
        self.show_nothing()

    # ── UI construction ───────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        intro = QLabel(
            "Types live in the Type-Register independently of Spaces (M-9). "
            "Define them here; place them into a Space with <i>Add Type</i> "
            "in that Space's tab.")
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #5D6D7E;")
        root.addWidget(intro)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_list_side())
        splitter.addWidget(self._build_detail_side())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 700])
        root.addWidget(splitter, 1)

        self._lbl_counts = QLabel("Types: 0   Unused: 0")
        root.addWidget(self._lbl_counts)

    def _build_list_side(self) -> QWidget:
        box = QFrame()
        box.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(box)

        title = QLabel("Type-Register (C-01.2)")
        title.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        lay.addWidget(title)

        self._list = QListWidget()
        self._list.currentItemChanged.connect(self._on_selection_changed)
        lay.addWidget(self._list, 1)

        row = QHBoxLayout()
        self._btn_new = QPushButton("+ New Type")
        self._btn_new.clicked.connect(lambda: self.type_create_requested.emit())
        self._btn_delete = QPushButton("− Delete")
        self._btn_delete.setToolTip(
            "Delete the Type from the Type-Register. Only possible while no "
            "Space instantiates it — removing a TypeUsage never deletes "
            "the Type itself (M-9).")
        self._btn_delete.clicked.connect(self._on_delete_clicked)
        row.addWidget(self._btn_new)
        row.addWidget(self._btn_delete)
        lay.addLayout(row)
        return box

    def _build_detail_side(self) -> QWidget:
        box = QFrame()
        box.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(box)

        self._grp_detail = QGroupBox("Type")
        gl = QVBoxLayout(self._grp_detail)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Name:"))
        self._name = QLineEdit()
        self._name.editingFinished.connect(self._emit_name)
        name_row.addWidget(self._name)
        gl.addLayout(name_row)

        self._usage = QLabel()
        self._usage.setWordWrap(True)
        self._usage.setStyleSheet("color: #7F8C8D; font-style: italic;")
        gl.addWidget(self._usage)

        self._sidecar = QCheckBox("Sidecar of a non-Markdown element")
        self._sidecar.setToolTip(
            "Mark this Type as the Sidecar of an element that is not defined "
            "in Markdown itself — a companion that carries its metadata. "
            "Every Space that uses the Type flags its box on the diagram.")
        self._sidecar.toggled.connect(self._emit_sidecar)
        gl.addWidget(self._sidecar)

        gl.addWidget(QLabel("Description:"))
        self._description = QTextEdit()
        self._description.setFixedHeight(64)
        self._description.installEventFilter(self)
        gl.addWidget(self._description)
        lay.addWidget(self._grp_detail)

        self._grp_fields = QGroupBox("Fields")
        fl = QVBoxLayout(self._grp_fields)

        self._field_table = QTableWidget(0, 3)
        self._field_table.setHorizontalHeaderLabels(["Name", "Type", "Req."])
        hh = self._field_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self._field_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self._field_table.setSelectionMode(
            QTableWidget.SelectionMode.ExtendedSelection)   # Ctrl/Shift-click
        self._field_table.installEventFilter(self)          # Ctrl+C / Ctrl+V
        self._field_table.setAlternatingRowColors(True)
        self._field_table.itemChanged.connect(self._on_field_item_changed)
        fl.addWidget(self._field_table, 1)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Add")
        btn_add.clicked.connect(self._on_add_field)
        btn_del = QPushButton("− Remove")
        btn_del.clicked.connect(self._on_remove_field)
        self._btn_copy  = QPushButton("Copy")
        self._btn_copy.setToolTip(
            "Copy the selected fields (Ctrl+C; Ctrl/Shift-click selects "
            "several) — paste them into any Type, including this one.")
        self._btn_copy.clicked.connect(self._on_copy_fields)
        self._btn_paste = QPushButton("Paste")
        self._btn_paste.clicked.connect(self._on_paste_fields)
        self._btn_up   = QPushButton("↑")
        self._btn_down = QPushButton("↓")
        self._btn_up.setToolTip("Move field up")
        self._btn_down.setToolTip("Move field down")
        self._btn_up.setFixedWidth(34)
        self._btn_down.setFixedWidth(34)
        self._btn_up.clicked.connect(lambda: self._move_field(-1))
        self._btn_down.clicked.connect(lambda: self._move_field(+1))
        for w in (btn_add, btn_del, self._btn_copy, self._btn_paste):
            btn_row.addWidget(w)
        btn_row.addStretch()
        btn_row.addWidget(self._btn_up)
        btn_row.addWidget(self._btn_down)
        fl.addLayout(btn_row)
        lay.addWidget(self._grp_fields, 1)

        self._placeholder = QLabel(
            "Select a Type on the left, or create one with <i>+ New Type</i>.")
        self._placeholder.setWordWrap(True)
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setStyleSheet("color: #95A5A6;")
        lay.addWidget(self._placeholder, 1)
        return box

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.FocusOut and obj is self._description:
            self._emit_description()
        elif event.type() == QEvent.Type.KeyPress and obj is self._field_table:
            # Only reached while the table itself has focus — a cell editor
            # is a child widget and keeps Ctrl+C/V for its own text. Type
            # first: the filter is live while the UI is still being built.
            if event.matches(QKeySequence.StandardKey.Copy):
                self._on_copy_fields()
                return True
            if event.matches(QKeySequence.StandardKey.Paste):
                self._on_paste_fields()
                return True
        return super().eventFilter(obj, event)

    # ── Public API (controller-facing) ────────────────────────────────

    def set_types(self, rows: List[TypeRow]) -> None:
        """(Re)fill the list, preserving the current selection where it
        still exists."""
        self._rows = list(rows)
        previous = self.selected_type_id()

        self._updating = True
        self._list.clear()
        for r in self._rows:
            if not r.space_names:
                where = "unused"
            elif len(r.space_names) == 1:
                where = r.space_names[0]
            else:
                where = f"{len(r.space_names)} Spaces"
            tag  = "   «Sidecar»" if r.sidecar else ""
            item = QListWidgetItem(
                f"{r.name}{tag}   — {r.field_count} fields, {where}")
            item.setData(Qt.ItemDataRole.UserRole, r.type_id)
            self._list.addItem(item)
        self._updating = False

        restored = self.select_type(previous) if previous else False
        if not restored:
            self._on_selection_changed()

        unused = sum(1 for r in self._rows if not r.space_names)
        self._lbl_counts.setText(f"Types: {len(self._rows)}   Unused: {unused}")

    def select_type(self, type_id: str) -> bool:
        for i in range(self._list.count()):
            if self._list.item(i).data(Qt.ItemDataRole.UserRole) == type_id:
                self._list.setCurrentRow(i)
                return True
        return False

    def show_type(self, type_def: TypeDefinition, space_names: List[str]) -> None:
        self._type = type_def
        self._updating = True

        self._name.setText(type_def.name)
        self._description.setPlainText(type_def.description)
        self._sidecar.setChecked(type_def.sidecar)
        if space_names:
            self._usage.setText(
                "Instantiated in: " + ", ".join(space_names)
                + " — edits apply to every one of them (RS-2).")
        else:
            self._usage.setText(
                "Not instantiated in any Space — C-04 reports this as "
                "hint REF-010; the Type can be deleted.")

        # Any model change repaints this table, so keep the user's row —
        # otherwise repeated field edits or ↑/↓ clicks lose the selection.
        previous_row = self._field_table.currentRow()
        self._field_table.setRowCount(0)
        for f in type_def.fields:
            self._append_field_row(f)
        if 0 <= previous_row < self._field_table.rowCount():
            self._field_table.setCurrentCell(previous_row, 0)
        self._updating = False

        self._grp_detail.setVisible(True)
        self._grp_fields.setVisible(True)
        self._placeholder.setVisible(False)
        self._btn_delete.setEnabled(not space_names)
        self._update_field_buttons()

    def show_nothing(self) -> None:
        self._type = None
        self._updating = True
        self._field_table.setRowCount(0)
        self._updating = False
        self._grp_detail.setVisible(False)
        self._grp_fields.setVisible(False)
        self._placeholder.setVisible(True)
        self._btn_delete.setEnabled(False)
        self._update_field_buttons()

    def set_paste_available(self, count: int, source_name: str = "") -> None:
        """The controller keeps the copied fields; the pane only needs to
        know whether — and how many — there are to paste."""
        self._clipboard_count = count
        self._btn_paste.setToolTip(
            f"Paste the {count} field(s) copied from '{source_name}' into "
            "this Type (Ctrl+V). Names that already exist here are numbered."
            if count else "Nothing copied yet — select fields and press Copy.")
        self._update_field_buttons()

    def select_fields(self, field_ids: List[str]) -> None:
        """Select the rows of the given fields (e.g. right after a paste)."""
        wanted = set(field_ids)
        model  = self._field_table.model()
        sel    = self._field_table.selectionModel()
        sel.clearSelection()
        for row in range(self._field_table.rowCount()):
            item = self._field_table.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) in wanted:
                sel.select(model.index(row, 0),
                           QItemSelectionModel.SelectionFlag.Select
                           | QItemSelectionModel.SelectionFlag.Rows)

    def selected_field_ids(self) -> List[str]:
        rows = sorted({i.row() for i in self._field_table.selectedIndexes()})
        return [self._field_table.item(r, 0).data(Qt.ItemDataRole.UserRole)
                for r in rows if self._field_table.item(r, 0)]

    def selected_type_id(self) -> Optional[str]:
        item = self._list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def set_status(self, msg: str) -> None:
        self._status_callback(msg)

    # ── Internal ──────────────────────────────────────────────────────

    def _on_selection_changed(self, *_args) -> None:
        if self._updating:
            return
        type_id = self.selected_type_id()
        if type_id is None:
            self.show_nothing()
        else:
            # The controller answers with show_type() — the pane never
            # looks a TypeDefinition up itself.
            self.type_selected.emit(type_id)

    def _on_delete_clicked(self) -> None:
        type_id = self.selected_type_id()
        if type_id:
            self.type_delete_requested.emit(type_id)

    def _append_field_row(self, f: Field) -> None:
        row = self._field_table.rowCount()
        self._field_table.insertRow(row)

        name_item = QTableWidgetItem(f.name)
        name_item.setData(Qt.ItemDataRole.UserRole, f.id)
        self._field_table.setItem(row, 0, name_item)

        type_cb = QComboBox()
        type_cb.addItems(DATA_TYPES)
        type_cb.setCurrentText(f.data_type.value if isinstance(f.data_type, DataType)
                               else str(f.data_type))
        type_cb.currentTextChanged.connect(lambda _, r=row: self._emit_field_change(r))
        self._field_table.setCellWidget(row, 1, type_cb)

        cb = QCheckBox()
        cb.setChecked(f.required)
        cb.stateChanged.connect(lambda _, r=row: self._emit_field_change(r))
        wrap = QWidget()
        wl   = QHBoxLayout(wrap)
        wl.addWidget(cb)
        wl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wl.setContentsMargins(0, 0, 0, 0)
        self._field_table.setCellWidget(row, 2, wrap)

    def _emit_field_change(self, row: int) -> None:
        if self._updating or not self._type or row < 0:
            return
        name_item = self._field_table.item(row, 0)
        if not name_item:
            return
        field_id = name_item.data(Qt.ItemDataRole.UserRole)
        type_w   = self._field_table.cellWidget(row, 1)
        data_type = type_w.currentText() if isinstance(type_w, QComboBox) else "text"
        req_w = self._field_table.cellWidget(row, 2)
        cb    = req_w.findChild(QCheckBox) if req_w else None

        old = next((f for f in self._type.fields if f.id == field_id), None)
        self.field_changed.emit(
            self._type.id, field_id, name_item.text(),
            old.description if old else "", data_type,
            cb.isChecked() if cb else False)

    def _on_field_item_changed(self, item: QTableWidgetItem) -> None:
        if not self._updating and item.column() == 0:
            self._emit_field_change(item.row())

    def _update_field_buttons(self) -> None:
        self._btn_copy.setEnabled(self._type is not None)
        self._btn_paste.setEnabled(self._type is not None
                                   and self._clipboard_count > 0)

    def _on_copy_fields(self) -> None:
        if self._type:
            self.fields_copy_requested.emit(self._type.id,
                                            self.selected_field_ids())

    def _on_paste_fields(self) -> None:
        if self._type and self._clipboard_count > 0:
            self.fields_paste_requested.emit(self._type.id)

    def _on_add_field(self) -> None:
        if self._type:
            self.field_added.emit(self._type.id)

    def _on_remove_field(self) -> None:
        if not self._type:
            return
        row  = self._field_table.currentRow()
        item = self._field_table.item(row, 0) if row >= 0 else None
        if item:
            self.field_removed.emit(self._type.id,
                                    item.data(Qt.ItemDataRole.UserRole))

    def _move_field(self, delta: int) -> None:
        if not self._type:
            return
        row = self._field_table.currentRow()
        new = row + delta
        if row < 0 or not (0 <= new < self._field_table.rowCount()):
            return
        self.field_moved.emit(self._type.id, row, new)
        self._field_table.setCurrentCell(new, 0)

    def _emit_name(self) -> None:
        if self._updating or not self._type:
            return
        name = self._name.text().strip()
        if name and name != self._type.name:
            self.type_name_changed.emit(self._type.id, name)
        elif not name:
            self._name.setText(self._type.name)   # KS-3 analogue: no empty name

    def _emit_sidecar(self, checked: bool) -> None:
        if self._updating or not self._type:
            return
        if checked != self._type.sidecar:
            self.type_sidecar_changed.emit(self._type.id, checked)

    def _emit_description(self) -> None:
        if self._updating or not self._type:
            return
        text = self._description.toPlainText()
        if text != self._type.description:
            self.type_description_changed.emit(self._type.id, text)

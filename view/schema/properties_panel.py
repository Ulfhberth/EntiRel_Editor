"""
SchemaPropertiesPanel — right-side panel for editing the selected element of the
Raumschema-Editor (C-03.2): a Type + its Fields, or a Link. Also surfaces
the latest C-04 ValidationReport (R-04.3: findings must be visible to the
user, not just block the save silently).

Emits fine-grained signals; the controller decides whether to wrap each
change in an undo command or apply it directly.
"""
from __future__ import annotations

from typing import List, Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit,
    QComboBox, QPushButton, QCheckBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QGroupBox, QScrollArea, QListWidget,
    QListWidgetItem,
)
from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtGui  import QFont, QColor

from model.schema.elements import (DataType, Field, Link, TypeDefinition,
                                    LINK_TYPE_SUGGESTIONS)
from view.schema.cardinality_display import CARDINALITY_LABELS, cardinality_to_label

DATA_TYPES = [dt.value for dt in DataType]

_SEVERITY_COLOR = {"F": QColor("#C0392B"), "W": QColor("#B7791F"), "H": QColor("#7F8C8D")}


class SchemaPropertiesPanel(QWidget):
    """Edit widget for the currently selected diagram element."""

    # ── Signals to controller ────────────────────────────────────────
    type_name_changed         = pyqtSignal(str, str)          # type_id, new_name
    type_description_changed  = pyqtSignal(str, str)          # type_id, new_description
    field_added                = pyqtSignal(str)                # type_id
    field_removed              = pyqtSignal(str, str)           # type_id, field_id
    field_changed              = pyqtSignal(str, str,           # type_id, field_id
                                            str, str, str, bool) # name, description, dataType, required
    link_name_changed          = pyqtSignal(str, str)           # link_id, new_name
    link_type_changed          = pyqtSignal(str, str)           # link_id, new_link_type
    link_description_changed   = pyqtSignal(str, str)           # link_id, new_description
    link_cardinality_changed   = pyqtSignal(str, str, str)      # link_id, source_label, target_label
    link_routing_changed       = pyqtSignal(str, str)           # link_id, routing

    def __init__(self, parent=None):
        super().__init__(parent)
        self._type: Optional[TypeDefinition] = None
        self._link: Optional[Link]           = None
        self._updating = False
        self._setup_ui()

    # ── UI construction ───────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self.setMinimumWidth(260)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        title = QLabel("Properties")
        title.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        root.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        root.addWidget(scroll, 1)

        content = QWidget()
        scroll.setWidget(content)
        self._cl = QVBoxLayout(content)
        self._cl.setContentsMargins(0, 0, 0, 0)
        self._cl.setSpacing(8)

        # ── Type group
        self._grp_type = QGroupBox("Type")
        gl = QVBoxLayout(self._grp_type)

        row = QHBoxLayout()
        row.addWidget(QLabel("Name:"))
        self._type_name = QLineEdit()
        self._type_name.editingFinished.connect(self._emit_type_name)
        row.addWidget(self._type_name)
        gl.addLayout(row)

        self._type_scope = QLabel()
        self._type_scope.setWordWrap(True)
        self._type_scope.setStyleSheet("color: #7F8C8D; font-style: italic;")
        gl.addWidget(self._type_scope)

        # Set in the Type-Register, so shown here read-only.
        self._type_sidecar = QLabel(
            "«Sidecar» of a non-Markdown element (set in the Type-Register).")
        self._type_sidecar.setWordWrap(True)
        self._type_sidecar.setStyleSheet("color: #1E7F74; font-style: italic;")
        gl.addWidget(self._type_sidecar)

        gl.addWidget(QLabel("Description:"))
        self._type_description = QTextEdit()
        self._type_description.setFixedHeight(50)
        self._type_description.installEventFilter(self)
        gl.addWidget(self._type_description)
        self._cl.addWidget(self._grp_type)

        # ── Field group
        self._grp_field = QGroupBox("Fields")
        al = QVBoxLayout(self._grp_field)

        self._field_table = QTableWidget(0, 3)
        self._field_table.setHorizontalHeaderLabels(["Name", "Type", "Req."])
        hh = self._field_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self._field_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self._field_table.setAlternatingRowColors(True)
        self._field_table.setMinimumHeight(140)
        self._field_table.itemChanged.connect(self._on_field_item_changed)
        al.addWidget(self._field_table)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Add")
        btn_add.clicked.connect(self._on_add_field)
        btn_del = QPushButton("− Remove")
        btn_del.clicked.connect(self._on_remove_field)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_del)
        al.addLayout(btn_row)
        self._cl.addWidget(self._grp_field)

        # ── Link group
        self._grp_link = QGroupBox("Link")
        rl = QVBoxLayout(self._grp_link)

        rn = QHBoxLayout()
        rn.addWidget(QLabel("Name:"))
        self._link_name = QLineEdit()
        self._link_name.editingFinished.connect(self._emit_link_name)
        rn.addWidget(self._link_name)
        rl.addLayout(rn)

        rt_row = QHBoxLayout()
        rt_row.addWidget(QLabel("Link type:"))
        self._link_type = QComboBox()
        self._link_type.setEditable(True)   # OP-A: suggestions, not a closed set
        self._link_type.addItems(LINK_TYPE_SUGGESTIONS)
        self._link_type.lineEdit().editingFinished.connect(self._emit_link_type)
        self._link_type.activated.connect(lambda _: self._emit_link_type())
        rt_row.addWidget(self._link_type)
        rl.addLayout(rt_row)

        rl.addWidget(QLabel("Description:"))
        self._link_description = QTextEdit()
        self._link_description.setFixedHeight(50)
        self._link_description.installEventFilter(self)
        rl.addWidget(self._link_description)

        rs = QHBoxLayout()
        rs.addWidget(QLabel("Source:"))
        self._src_card = QComboBox()
        self._src_card.addItems(CARDINALITY_LABELS)
        self._src_card.currentTextChanged.connect(self._emit_cardinality)
        rs.addWidget(self._src_card)
        rl.addLayout(rs)

        rt = QHBoxLayout()
        rt.addWidget(QLabel("Target:"))
        self._tgt_card = QComboBox()
        self._tgt_card.addItems(CARDINALITY_LABELS)
        self._tgt_card.setCurrentText("0..N")   # RS-5 default
        self._tgt_card.currentTextChanged.connect(self._emit_cardinality)
        rt.addWidget(self._tgt_card)
        rl.addLayout(rt)

        rr = QHBoxLayout()
        rr.addWidget(QLabel("Routing:"))
        self._routing_cb = QComboBox()
        self._routing_cb.addItem("Straight", "straight")
        self._routing_cb.addItem("Angled",   "angled")
        self._routing_cb.currentIndexChanged.connect(self._emit_routing)
        rr.addWidget(self._routing_cb)
        rl.addLayout(rr)
        self._cl.addWidget(self._grp_link)

        self._cl.addStretch()

        # ── Validation findings (C-04) — always visible, independent of selection
        self._grp_findings = QGroupBox("Validation")
        fl = QVBoxLayout(self._grp_findings)
        self._findings_list = QListWidget()
        self._findings_list.setMaximumHeight(120)
        fl.addWidget(self._findings_list)
        root.addWidget(self._grp_findings)
        self._grp_findings.setVisible(False)

        self.show_nothing()

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.FocusOut:
            if obj is self._type_description:
                self._emit_type_description()
            elif obj is self._link_description:
                self._emit_link_description()
        return super().eventFilter(obj, event)

    # ── Public API ────────────────────────────────────────────────────

    def show_nothing(self) -> None:
        self._type = None
        self._link = None
        self._grp_type.setVisible(False)
        self._grp_field.setVisible(False)
        self._grp_link.setVisible(False)

    def show_type(self, type_def: TypeDefinition, space_count: int = 1) -> None:
        """`space_count` is how many Spaces instantiate this Type. Since
        M-9 a Type is shared between Spaces, so RS-2's "changes affect all
        TypeUsages of this Type" needs to be visible before editing."""
        self._type = type_def
        self._link = None
        self._updating = True

        self._type_scope.setText(
            "Shared Type — edits apply to all "
            f"{space_count} Spaces using it (RS-2)." if space_count > 1
            else "Used in this Space only.")
        self._type_sidecar.setVisible(type_def.sidecar)
        self._type_name.setText(type_def.name)
        self._type_description.setPlainText(type_def.description)
        self._field_table.setRowCount(0)
        for f in type_def.fields:
            self._append_field_row(f)

        self._updating = False
        self._grp_type.setVisible(True)
        self._grp_field.setVisible(True)
        self._grp_link.setVisible(False)

    def show_link(self, link: Link) -> None:
        self._type = None
        self._link = link
        self._updating = True

        self._link_name.setText(link.name)
        self._link_type.setCurrentText(link.link_type)
        self._link_description.setPlainText(link.description)
        self._src_card.setCurrentText(cardinality_to_label(link.source_cardinality))
        self._tgt_card.setCurrentText(cardinality_to_label(link.cardinality))

        self._updating = False
        self._grp_type.setVisible(False)
        self._grp_field.setVisible(False)
        self._grp_link.setVisible(True)

    def set_link_routing(self, routing: str) -> None:
        self._updating = True
        idx = self._routing_cb.findData(routing)
        self._routing_cb.setCurrentIndex(idx if idx >= 0 else 0)
        self._updating = False

    def set_findings(self, findings: List) -> None:
        self._findings_list.clear()
        self._grp_findings.setVisible(bool(findings))
        for f in findings:
            text = f"[{f.severity}] {f.code}: {f.message}"
            item = QListWidgetItem(text)
            item.setForeground(_SEVERITY_COLOR.get(f.severity, QColor("black")))
            self._findings_list.addItem(item)

    # ── Internal helpers ──────────────────────────────────────────────

    def _append_field_row(self, f: Field) -> None:
        row = self._field_table.rowCount()
        self._field_table.insertRow(row)

        name_item = QTableWidgetItem(f.name)
        name_item.setData(Qt.ItemDataRole.UserRole, f.id)
        self._field_table.setItem(row, 0, name_item)

        type_cb = QComboBox()
        type_cb.addItems(DATA_TYPES)
        type_cb.setCurrentText(f.data_type.value)
        type_cb.currentTextChanged.connect(
            lambda _, r=row: self._emit_field_change(r))
        self._field_table.setCellWidget(row, 1, type_cb)

        cb = QCheckBox()
        cb.setChecked(f.required)
        cb.stateChanged.connect(lambda _, r=row: self._emit_field_change(r))
        self._field_table.setCellWidget(row, 2, self._center(cb))

    @staticmethod
    def _center(widget: QWidget) -> QWidget:
        wrap = QWidget()
        lay  = QHBoxLayout(wrap)
        lay.addWidget(widget)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(0, 0, 0, 0)
        return wrap

    def _emit_field_change(self, row: int) -> None:
        if self._updating or not self._type or row < 0:
            return
        name_item = self._field_table.item(row, 0)
        if not name_item:
            return

        field_id  = name_item.data(Qt.ItemDataRole.UserRole)
        name      = name_item.text()
        type_w    = self._field_table.cellWidget(row, 1)
        data_type = type_w.currentText() if isinstance(type_w, QComboBox) else "text"

        req_w = self._field_table.cellWidget(row, 2)
        cb    = req_w.findChild(QCheckBox) if req_w else None
        required = cb.isChecked() if cb else False

        old = next((f for f in self._type.fields if f.id == field_id), None)
        description = old.description if old else ""

        self.field_changed.emit(self._type.id, field_id, name, description,
                                 data_type, required)

    def _on_field_item_changed(self, item: QTableWidgetItem) -> None:
        if not self._updating and item.column() == 0:
            self._emit_field_change(item.row())

    def _on_add_field(self) -> None:
        if self._type:
            self.field_added.emit(self._type.id)

    def _on_remove_field(self) -> None:
        if not self._type:
            return
        row = self._field_table.currentRow()
        if row >= 0:
            item = self._field_table.item(row, 0)
            if item:
                self.field_removed.emit(
                    self._type.id, item.data(Qt.ItemDataRole.UserRole))

    def _emit_type_name(self) -> None:
        if self._updating or not self._type:
            return
        name = self._type_name.text().strip()
        if name and name != self._type.name:
            self.type_name_changed.emit(self._type.id, name)

    def _emit_type_description(self) -> None:
        if self._updating or not self._type:
            return
        text = self._type_description.toPlainText()
        if text != self._type.description:
            self.type_description_changed.emit(self._type.id, text)

    def _emit_link_name(self) -> None:
        if self._updating or not self._link:
            return
        name = self._link_name.text().strip()
        if name != self._link.name:
            self.link_name_changed.emit(self._link.id, name)

    def _emit_link_type(self) -> None:
        if self._updating or not self._link:
            return
        link_type = self._link_type.currentText().strip()
        if link_type and link_type != self._link.link_type:
            self.link_type_changed.emit(self._link.id, link_type)

    def _emit_link_description(self) -> None:
        if self._updating or not self._link:
            return
        text = self._link_description.toPlainText()
        if text != self._link.description:
            self.link_description_changed.emit(self._link.id, text)

    def _emit_cardinality(self) -> None:
        if self._updating or not self._link:
            return
        self.link_cardinality_changed.emit(
            self._link.id,
            self._src_card.currentText(),
            self._tgt_card.currentText(),
        )

    def _emit_routing(self) -> None:
        if self._updating or not self._link:
            return
        routing = self._routing_cb.currentData()
        if routing:
            self.link_routing_changed.emit(self._link.id, routing)

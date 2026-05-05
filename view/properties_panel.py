"""
PropertiesPanel — right-side panel for editing the selected ERD element.

Emits fine-grained signals; the controller decides whether to wrap
each change in an undo command or apply it directly.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QComboBox, QPushButton, QCheckBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QGroupBox, QScrollArea,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui  import QFont

from model.elements import Entity, Attribute, Relationship, DataType

DATA_TYPES    = [dt.value for dt in DataType]
CARDINALITIES = ["1", "N", "M", "0..1", "1..N", "0..N"]


class PropertiesPanel(QWidget):
    """Edit widget for the currently selected diagram element."""

    # ── Signals to controller ────────────────────────────────────────
    entity_name_changed          = pyqtSignal(str, str)         # entity_id, new_name
    attribute_added              = pyqtSignal(str)              # entity_id
    attribute_removed            = pyqtSignal(str, str)         # entity_id, attr_id
    attribute_changed            = pyqtSignal(str, str,         # entity_id, attr_id
                                              str, str,         # name, data_type
                                              bool, bool, bool) # pk, fk, nullable
    relationship_name_changed    = pyqtSignal(str, str)         # rel_id, new_name
    relationship_card_changed    = pyqtSignal(str, str, str)    # rel_id, src, tgt
    relationship_routing_changed = pyqtSignal(str, str)         # rel_id, routing

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entity:       Optional[Entity]       = None
        self._relationship: Optional[Relationship] = None
        self._updating = False
        self._setup_ui()

    # ── UI construction ───────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self.setMinimumWidth(240)
        self.setMaximumWidth(310)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        title = QLabel("Properties")
        title.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        root.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        root.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        self._cl = QVBoxLayout(content)
        self._cl.setContentsMargins(0, 0, 0, 0)
        self._cl.setSpacing(8)

        # ── Entity group
        self._grp_entity = QGroupBox("Entity")
        gl = QVBoxLayout(self._grp_entity)

        row = QHBoxLayout()
        row.addWidget(QLabel("Name:"))
        self._ent_name = QLineEdit()
        self._ent_name.editingFinished.connect(self._emit_entity_name)
        row.addWidget(self._ent_name)
        gl.addLayout(row)
        self._cl.addWidget(self._grp_entity)

        # ── Attribute group
        self._grp_attr = QGroupBox("Attributes")
        al = QVBoxLayout(self._grp_attr)

        self._attr_table = QTableWidget(0, 5)
        self._attr_table.setHorizontalHeaderLabels(
            ["Name", "Type", "PK", "FK", "NULL"])
        hh = self._attr_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self._attr_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self._attr_table.setAlternatingRowColors(True)
        self._attr_table.setMinimumHeight(160)
        self._attr_table.itemChanged.connect(self._on_attr_item_changed)
        al.addWidget(self._attr_table)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Add")
        btn_add.clicked.connect(self._on_add_attr)
        btn_del = QPushButton("− Remove")
        btn_del.clicked.connect(self._on_remove_attr)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_del)
        al.addLayout(btn_row)
        self._cl.addWidget(self._grp_attr)

        # ── Relationship group
        self._grp_rel = QGroupBox("Relationship")
        rl = QVBoxLayout(self._grp_rel)

        rn = QHBoxLayout()
        rn.addWidget(QLabel("Name:"))
        self._rel_name = QLineEdit()
        self._rel_name.editingFinished.connect(self._emit_rel_name)
        rn.addWidget(self._rel_name)
        rl.addLayout(rn)

        rs = QHBoxLayout()
        rs.addWidget(QLabel("Source:"))
        self._src_card = QComboBox()
        self._src_card.addItems(CARDINALITIES)
        self._src_card.currentTextChanged.connect(self._emit_cardinality)
        rs.addWidget(self._src_card)
        rl.addLayout(rs)

        rt = QHBoxLayout()
        rt.addWidget(QLabel("Target:"))
        self._tgt_card = QComboBox()
        self._tgt_card.addItems(CARDINALITIES)
        self._tgt_card.setCurrentText("N")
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
        self._cl.addWidget(self._grp_rel)

        self._cl.addStretch()
        self.show_nothing()

    # ── Public API ────────────────────────────────────────────────────

    def show_nothing(self) -> None:
        self._entity       = None
        self._relationship = None
        self._grp_entity.setVisible(False)
        self._grp_attr.setVisible(False)
        self._grp_rel.setVisible(False)

    def show_entity(self, entity: Entity) -> None:
        self._entity       = entity
        self._relationship = None
        self._updating = True

        self._ent_name.setText(entity.name)
        self._attr_table.setRowCount(0)
        for attr in entity.attributes:
            self._append_attr_row(attr)

        self._updating = False
        self._grp_entity.setVisible(True)
        self._grp_attr.setVisible(True)
        self._grp_rel.setVisible(False)

    def show_relationship(self, rel: Relationship) -> None:
        self._entity       = None
        self._relationship = rel
        self._updating = True

        self._rel_name.setText(rel.name)
        self._src_card.setCurrentText(rel.source_cardinality)
        self._tgt_card.setCurrentText(rel.target_cardinality)
        idx = self._routing_cb.findData(rel.routing)
        self._routing_cb.setCurrentIndex(idx if idx >= 0 else 0)

        self._updating = False
        self._grp_entity.setVisible(False)
        self._grp_attr.setVisible(False)
        self._grp_rel.setVisible(True)

    # ── Internal helpers ──────────────────────────────────────────────

    def _append_attr_row(self, attr: Attribute) -> None:
        row = self._attr_table.rowCount()
        self._attr_table.insertRow(row)

        name_item = QTableWidgetItem(attr.name)
        name_item.setData(Qt.ItemDataRole.UserRole, attr.id)
        self._attr_table.setItem(row, 0, name_item)

        type_cb = QComboBox()
        type_cb.addItems(DATA_TYPES)
        type_cb.setCurrentText(attr.data_type)
        type_cb.currentTextChanged.connect(
            lambda _, r=row: self._emit_attr_change(r))
        self._attr_table.setCellWidget(row, 1, type_cb)

        for col, checked in ((2, attr.is_primary_key),
                              (3, attr.is_foreign_key),
                              (4, attr.is_nullable)):
            cb = QCheckBox()
            cb.setChecked(checked)
            cb.stateChanged.connect(
                lambda _, r=row: self._emit_attr_change(r))
            self._attr_table.setCellWidget(row, col, self._center(cb))

    @staticmethod
    def _center(widget: QWidget) -> QWidget:
        wrap = QWidget()
        lay  = QHBoxLayout(wrap)
        lay.addWidget(widget)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(0, 0, 0, 0)
        return wrap

    def _emit_attr_change(self, row: int) -> None:
        if self._updating or not self._entity or row < 0:
            return
        name_item = self._attr_table.item(row, 0)
        if not name_item:
            return

        attr_id   = name_item.data(Qt.ItemDataRole.UserRole)
        name      = name_item.text()
        type_w    = self._attr_table.cellWidget(row, 1)
        data_type = type_w.currentText() if isinstance(type_w, QComboBox) else "VARCHAR"

        def cb_val(col: int) -> bool:
            w = self._attr_table.cellWidget(row, col)
            if w:
                cb = w.findChild(QCheckBox)
                return cb.isChecked() if cb else False
            return False

        self.attribute_changed.emit(
            self._entity.id, attr_id, name, data_type,
            cb_val(2), cb_val(3), cb_val(4),
        )

    def _on_attr_item_changed(self, item: QTableWidgetItem) -> None:
        if not self._updating and item.column() == 0:
            self._emit_attr_change(item.row())

    def _on_add_attr(self) -> None:
        if self._entity:
            self.attribute_added.emit(self._entity.id)

    def _on_remove_attr(self) -> None:
        if not self._entity:
            return
        row = self._attr_table.currentRow()
        if row >= 0:
            item = self._attr_table.item(row, 0)
            if item:
                self.attribute_removed.emit(
                    self._entity.id,
                    item.data(Qt.ItemDataRole.UserRole))

    def _emit_entity_name(self) -> None:
        if self._updating or not self._entity:
            return
        name = self._ent_name.text().strip()
        if name and name != self._entity.name:
            self.entity_name_changed.emit(self._entity.id, name)

    def _emit_rel_name(self) -> None:
        if self._updating or not self._relationship:
            return
        name = self._rel_name.text().strip()
        if name != self._relationship.name:
            self.relationship_name_changed.emit(self._relationship.id, name)

    def _emit_cardinality(self) -> None:
        if self._updating or not self._relationship:
            return
        self.relationship_card_changed.emit(
            self._relationship.id,
            self._src_card.currentText(),
            self._tgt_card.currentText(),
        )

    def _emit_routing(self) -> None:
        if self._updating or not self._relationship:
            return
        routing = self._routing_cb.currentData()
        if routing != self._relationship.routing:
            self.relationship_routing_changed.emit(self._relationship.id, routing)

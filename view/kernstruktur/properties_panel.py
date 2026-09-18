"""
KernstrukturPropertiesPanel — right-side panel for editing the selected
element of the Kernstruktur-Editor (C-03.1): a Space or a SpaceRelation.
Also surfaces the latest C-04 ValidationReport, same as
SchemaPropertiesPanel.
"""
from __future__ import annotations

from typing import List, Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit,
    QComboBox, QGroupBox, QScrollArea, QListWidget, QListWidgetItem,
)
from PyQt6.QtCore import QEvent, pyqtSignal
from PyQt6.QtGui  import QFont, QColor

from model.schema.elements import Space, SpaceRelation
from view.kernstruktur.direction_display import DIRECTION_LABELS

_SEVERITY_COLOR = {"F": QColor("#C0392B"), "W": QColor("#B7791F"), "H": QColor("#7F8C8D")}


class KernstrukturPropertiesPanel(QWidget):

    space_name_changed        = pyqtSignal(str, str)   # space_id, new_name
    space_description_changed = pyqtSignal(str, str)   # space_id, new_description
    relation_name_changed        = pyqtSignal(str, str)   # relation_id, new_name
    relation_description_changed = pyqtSignal(str, str)   # relation_id, new_description
    relation_direction_changed    = pyqtSignal(str, str)   # relation_id, new_direction

    def __init__(self, parent=None):
        super().__init__(parent)
        self._space:    Optional[Space]         = None
        self._relation: Optional[SpaceRelation] = None
        self._updating = False
        self._setup_ui()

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

        # ── Space group
        self._grp_space = QGroupBox("Space")
        gl = QVBoxLayout(self._grp_space)

        row = QHBoxLayout()
        row.addWidget(QLabel("Name:"))
        self._space_name = QLineEdit()
        self._space_name.editingFinished.connect(self._emit_space_name)
        row.addWidget(self._space_name)
        gl.addLayout(row)

        gl.addWidget(QLabel("Description:"))
        self._space_description = QTextEdit()
        self._space_description.setFixedHeight(60)
        self._space_description.installEventFilter(self)
        gl.addWidget(self._space_description)
        self._cl.addWidget(self._grp_space)

        # ── Relation group
        self._grp_relation = QGroupBox("Space Relation")
        rl = QVBoxLayout(self._grp_relation)

        rn = QHBoxLayout()
        rn.addWidget(QLabel("Name:"))
        self._relation_name = QLineEdit()
        self._relation_name.editingFinished.connect(self._emit_relation_name)
        rn.addWidget(self._relation_name)
        rl.addLayout(rn)

        rl.addWidget(QLabel("Description:"))
        self._relation_description = QTextEdit()
        self._relation_description.setFixedHeight(60)
        self._relation_description.installEventFilter(self)
        rl.addWidget(self._relation_description)

        rd = QHBoxLayout()
        rd.addWidget(QLabel("Direction:"))
        self._relation_direction = QComboBox()
        for value, label in DIRECTION_LABELS.items():
            self._relation_direction.addItem(label, value)
        self._relation_direction.currentIndexChanged.connect(self._emit_relation_direction)
        rd.addWidget(self._relation_direction)
        rl.addLayout(rd)

        self._cl.addWidget(self._grp_relation)

        self._cl.addStretch()

        # ── Validation findings (C-04)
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
            if obj is self._space_description:
                self._emit_space_description()
            elif obj is self._relation_description:
                self._emit_relation_description()
        return super().eventFilter(obj, event)

    # ── Public API ────────────────────────────────────────────────────

    def show_nothing(self) -> None:
        self._space    = None
        self._relation = None
        self._grp_space.setVisible(False)
        self._grp_relation.setVisible(False)

    def show_space(self, space: Space) -> None:
        self._space    = space
        self._relation = None
        self._updating  = True
        self._space_name.setText(space.name)
        self._space_description.setPlainText(space.description)
        self._updating  = False
        self._grp_space.setVisible(True)
        self._grp_relation.setVisible(False)

    def show_relation(self, relation: SpaceRelation) -> None:
        self._space    = None
        self._relation = relation
        self._updating  = True
        self._relation_name.setText(relation.name)
        self._relation_description.setPlainText(relation.description)
        idx = self._relation_direction.findData(relation.direction)
        self._relation_direction.setCurrentIndex(idx if idx >= 0 else 0)
        self._updating  = False
        self._grp_space.setVisible(False)
        self._grp_relation.setVisible(True)

    def set_findings(self, findings: List) -> None:
        self._findings_list.clear()
        self._grp_findings.setVisible(bool(findings))
        for f in findings:
            text = f"[{f.severity}] {f.code}: {f.message}"
            item = QListWidgetItem(text)
            item.setForeground(_SEVERITY_COLOR.get(f.severity, QColor("black")))
            self._findings_list.addItem(item)

    # ── Internal helpers ──────────────────────────────────────────────

    def _emit_space_name(self) -> None:
        if self._updating or not self._space:
            return
        name = self._space_name.text().strip()
        if name and name != self._space.name:
            self.space_name_changed.emit(self._space.id, name)

    def _emit_space_description(self) -> None:
        if self._updating or not self._space:
            return
        text = self._space_description.toPlainText()
        if text != self._space.description:
            self.space_description_changed.emit(self._space.id, text)

    def _emit_relation_name(self) -> None:
        if self._updating or not self._relation:
            return
        name = self._relation_name.text().strip()
        if name != self._relation.name:
            self.relation_name_changed.emit(self._relation.id, name)

    def _emit_relation_description(self) -> None:
        if self._updating or not self._relation:
            return
        text = self._relation_description.toPlainText()
        if text != self._relation.description:
            self.relation_description_changed.emit(self._relation.id, text)

    def _emit_relation_direction(self) -> None:
        if self._updating or not self._relation:
            return
        direction = self._relation_direction.currentData()
        if direction and direction != self._relation.direction:
            self.relation_direction_changed.emit(self._relation.id, direction)

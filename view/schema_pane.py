"""
SchemaPane — embeddable toolbox + canvas + properties + local counts for
one Space's Raumschema-Editor (C-03.2). One instance is created per open
Space tab by AppController.
"""
from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QToolButton, QFrame, QSizePolicy,
)
from PyQt6.QtCore import Qt, QSize

from view.schema.canvas           import SchemaCanvas, SchemaToolMode
from view.schema.properties_panel import SchemaPropertiesPanel
from view.pane_style              import TOOLBOX_STYLE


class SchemaPane(QWidget):

    def __init__(self, status_callback: Optional[Callable[[str], None]] = None, parent=None):
        super().__init__(parent)
        self._status_callback = status_callback or (lambda msg: None)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_toolbox())

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        self.canvas     = SchemaCanvas()
        self.properties = SchemaPropertiesPanel()
        self.properties.setMaximumWidth(320)
        body.addWidget(self.canvas, 1)
        body.addWidget(self.properties, 0)
        right.addLayout(body, 1)

        counts = QHBoxLayout()
        self._lbl_counts = QLabel("TypeUsages: 0   Links: 0")
        counts.addWidget(self._lbl_counts)
        counts.addStretch()
        right.addLayout(counts)

        layout.addLayout(right, 1)

    def _build_toolbox(self) -> QFrame:
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        frame.setFixedWidth(80)
        frame.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        def _btn(label: str, tip: str) -> QToolButton:
            b = QToolButton()
            b.setText(label)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setFixedSize(QSize(72, 56))
            b.setStyleSheet(TOOLBOX_STYLE)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            return b

        self._tb_select = _btn("Select", "Select / Move")
        self._tb_type   = _btn("Add\nType", "Add Type")
        self._tb_link   = _btn("Add\nLink", "Add Link")
        self._tb_select.setChecked(True)

        layout.addWidget(self._tb_select)
        layout.addWidget(self._tb_type)
        layout.addWidget(self._tb_link)
        layout.addStretch()

        self._tb_select.clicked.connect(lambda: self.activate_tool(SchemaToolMode.SELECT))
        self._tb_type.clicked.connect(lambda: self.activate_tool(SchemaToolMode.ADD_TYPE))
        self._tb_link.clicked.connect(lambda: self.activate_tool(SchemaToolMode.ADD_LINK))
        return frame

    # ── Public API ────────────────────────────────────────────────────

    def activate_tool(self, mode: SchemaToolMode) -> None:
        self._tb_select.setChecked(mode == SchemaToolMode.SELECT)
        self._tb_type.setChecked(mode == SchemaToolMode.ADD_TYPE)
        self._tb_link.setChecked(mode == SchemaToolMode.ADD_LINK)
        self.canvas.set_tool_mode(mode)

    def update_counts(self, type_usages: int, links: int) -> None:
        """RS-9: counts of *this* Space — TypeUsages, not Types, since a
        Type may be instantiated in several Spaces (M-9)."""
        self._lbl_counts.setText(f"TypeUsages: {type_usages}   Links: {links}")

    def set_status(self, msg: str) -> None:
        self._status_callback(msg)

"""
KernstrukturPane — embeddable toolbox + canvas + properties + local counts
for the Kernstruktur-Editor (C-03.1). This is the app's permanent tab 0,
built once by AppController and hosted by AppWindow.
"""
from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QToolButton, QFrame, QSizePolicy,
)
from PyQt6.QtCore import Qt, QSize

from view.kernstruktur.canvas             import KernstrukturCanvas, KernstrukturToolMode
from view.kernstruktur.properties_panel   import KernstrukturPropertiesPanel
from view.pane_style                       import TOOLBOX_STYLE


class KernstrukturPane(QWidget):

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
        self.canvas     = KernstrukturCanvas()
        self.properties = KernstrukturPropertiesPanel()
        self.properties.setMaximumWidth(320)
        body.addWidget(self.canvas, 1)
        body.addWidget(self.properties, 0)
        right.addLayout(body, 1)

        counts = QHBoxLayout()
        self._lbl_counts = QLabel("Spaces: 0   Relations: 0")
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

        self._tb_select  = _btn("Select",        "Select / Move")
        self._tb_space   = _btn("Add\nSpace",    "Add Space")
        self._tb_relation = _btn("Add\nRelation", "Add Space Relation")
        self._tb_select.setChecked(True)

        layout.addWidget(self._tb_select)
        layout.addWidget(self._tb_space)
        layout.addWidget(self._tb_relation)
        layout.addStretch()

        self._tb_select.clicked.connect(lambda: self.activate_tool(KernstrukturToolMode.SELECT))
        self._tb_space.clicked.connect(lambda: self.activate_tool(KernstrukturToolMode.ADD_SPACE))
        self._tb_relation.clicked.connect(lambda: self.activate_tool(KernstrukturToolMode.ADD_RELATION))
        return frame

    # ── Public API ────────────────────────────────────────────────────

    def activate_tool(self, mode: KernstrukturToolMode) -> None:
        self._tb_select.setChecked(mode == KernstrukturToolMode.SELECT)
        self._tb_space.setChecked(mode == KernstrukturToolMode.ADD_SPACE)
        self._tb_relation.setChecked(mode == KernstrukturToolMode.ADD_RELATION)
        self.canvas.set_tool_mode(mode)

    def update_counts(self, spaces: int, relations: int) -> None:
        self._lbl_counts.setText(f"Spaces: {spaces}   Relations: {relations}")

    def set_status(self, msg: str) -> None:
        self._status_callback(msg)

"""
BaseCanvas — shared QGraphicsView/Scene logic for all diagram types.

Concrete canvas classes (SchemaCanvas, KernstrukturCanvas) inherit from
these and implement only the diagram-specific template methods. Reused by
two canvases again now that the Kernstruktur-Editor (C-03.1) exists
alongside the Raumschema-Editor (C-03.2) — it was folded into SchemaCanvas
directly while there was only one canvas in the app.
"""
from __future__ import annotations

from typing import Dict

from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene
from PyQt6.QtCore    import Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui     import QPainter, QBrush, QColor, QPen


class BaseScene(QGraphicsScene):
    _COL_GRID_MINOR = QColor(210, 214, 220, 160)
    _COL_GRID_MAJOR = QColor(180, 185, 195, 200)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSceneRect(-5000, -5000, 10000, 10000)
        self.snap_enabled: bool = False
        self.grid_size:    int  = 20

    def snap_point(self, x: float, y: float) -> QPointF:
        g = self.grid_size
        return QPointF(round(x / g) * g, round(y / g) * g)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        if not self.snap_enabled:
            return

        g = self.grid_size
        left   = int(rect.left())   - (int(rect.left())   % g)
        top    = int(rect.top())    - (int(rect.top())    % g)
        right  = int(rect.right())  + g
        bottom = int(rect.bottom()) + g

        minor_pen = QPen(self._COL_GRID_MINOR)
        minor_pen.setWidth(0)
        major_pen = QPen(self._COL_GRID_MAJOR)
        major_pen.setWidth(0)
        major_every = g * 5

        painter.save()
        x = left
        while x <= right:
            painter.setPen(major_pen if x % major_every == 0 else minor_pen)
            painter.drawLine(x, int(top), x, int(bottom))
            x += g
        y = top
        while y <= bottom:
            painter.setPen(major_pen if y % major_every == 0 else minor_pen)
            painter.drawLine(int(left), y, int(right), y)
            y += g
        painter.restore()


class BaseCanvas(QGraphicsView):

    delete_requested  = pyqtSignal()
    selection_cleared = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_origins: Dict[str, tuple[float, float]] = {}
        self._tool_mode = None
        self._setup_view()

    # ── View setup ────────────────────────────────────────────────────

    def _setup_view(self) -> None:
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor("#F0F2F5")))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)

    # ── Snap / grid ───────────────────────────────────────────────────

    def set_snap(self, enabled: bool, grid_size: int = 20) -> None:
        self._scene.snap_enabled = enabled
        self._scene.grid_size    = grid_size
        self._scene.update()

    @property
    def snap_enabled(self) -> bool:
        return self._scene.snap_enabled

    # ── Zoom ──────────────────────────────────────────────────────────

    def zoom_to_fit(self) -> None:
        if self._zoom_to_fit_items():
            rect = self._scene.itemsBoundingRect().adjusted(-50, -50, 50, 50)
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def zoom_reset(self) -> None:
        self.resetTransform()

    # ── Tool mode ─────────────────────────────────────────────────────

    def set_tool_mode(self, mode) -> None:
        self._tool_mode = mode
        self._cancel_active_drawing()
        self._apply_tool_drag_mode(mode)

    # ── Event handlers ────────────────────────────────────────────────

    def wheelEvent(self, event) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_requested.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self._cancel_active_drawing()
            self._scene.clearSelection()
        elif event.key() == Qt.Key.Key_Space:
            self._center_on_selected()
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            raw_pos = self.mapToScene(event.pos())
            snapped = (self._scene.snap_point(raw_pos.x(), raw_pos.y())
                       if self._scene.snap_enabled else raw_pos)
            if self._handle_left_press(raw_pos, snapped):
                return
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._record_drag_origins()

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._handle_drag_release()
            self._drag_origins.clear()

    # ── Internal helpers ──────────────────────────────────────────────

    def _center_on_selected(self) -> None:
        selected = self._scene.selectedItems()
        if not selected:
            return
        if len(selected) == 1:
            self.centerOn(selected[0])
        else:
            rect = selected[0].sceneBoundingRect()
            for item in selected[1:]:
                rect = rect.united(item.sceneBoundingRect())
            self.centerOn(rect.center())

    def _record_drag_origins(self) -> None:
        self._drag_origins.clear()
        for item in self._scene.selectedItems():
            if hasattr(item, 'usage_id'):
                p = item.pos()
                self._drag_origins[item.usage_id] = (p.x(), p.y())
            elif hasattr(item, 'space_id'):
                p = item.pos()
                self._drag_origins[item.space_id] = (p.x(), p.y())

    # ── Template methods (raise NotImplementedError — no abc due to Qt metaclass) ──

    def _cancel_active_drawing(self) -> None:
        raise NotImplementedError

    def _zoom_to_fit_items(self) -> list:
        raise NotImplementedError

    def clear_all(self) -> None:
        raise NotImplementedError

    def _handle_left_press(self, raw_pos: QPointF, snapped_pos: QPointF) -> bool:
        """Return True if event was fully handled (prevents super() call)."""
        raise NotImplementedError

    def _handle_drag_release(self) -> None:
        raise NotImplementedError

    def _apply_tool_drag_mode(self, mode) -> None:
        raise NotImplementedError

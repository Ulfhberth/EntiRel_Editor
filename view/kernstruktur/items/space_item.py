"""
SpaceGraphicsItem — visual block representing a Space in the
Kernstruktur-Editor (C-03.1). Draggable, selectable; double-click opens (or
reopens) that Space's Schema-Editor tab.
"""
from __future__ import annotations

from PyQt6.QtWidgets import QGraphicsObject, QGraphicsItem
from PyQt6.QtCore    import Qt, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui     import QPainter, QColor, QPen, QFont, QPainterPath, QFontMetrics

from model.schema.elements import Point, Space

SPACE_WIDTH   = 170
SPACE_HEIGHT  = 60
SHADOW_OFFSET = 4

COL_BODY       = QColor("#6C3483")
COL_BORDER     = QColor("#4A235A")
COL_BORDER_SEL = QColor("#E74C3C")
COL_TEXT       = QColor("#FFFFFF")
COL_SHADOW     = QColor(0, 0, 0, 40)


class SpaceGraphicsItem(QGraphicsObject):
    position_changed    = pyqtSignal(str, float, float)  # space_id, x, y
    space_selected       = pyqtSignal(str)                # space_id
    space_double_clicked = pyqtSignal(str)                # space_id

    def __init__(self, space: Space, position: Point, parent=None):
        super().__init__(parent)
        self._space = space
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
            | QGraphicsItem.GraphicsItemFlag.ItemSendsScenePositionChanges
        )
        self.setPos(position.x, position.y)
        self.setZValue(1)

    # ── Public API ───────────────────────────────────────────────────

    @property
    def space_id(self) -> str:
        return self._space.id

    @property
    def space(self) -> Space:
        return self._space

    @property
    def visual_width(self) -> float:
        fm = QFontMetrics(QFont("Arial", 10, QFont.Weight.Bold))
        return max(float(SPACE_WIDTH), fm.horizontalAdvance(self._space.name) + 32)

    @property
    def visual_height(self) -> float:
        return float(SPACE_HEIGHT)

    def update_space(self, space: Space) -> None:
        self._space = space
        self.prepareGeometryChange()
        self.update()

    def update_position(self, x: float, y: float) -> None:
        self.setPos(x, y)

    def get_center(self) -> QPointF:
        return self.mapToScene(
            QPointF(self.visual_width / 2, self.visual_height / 2))

    # ── QGraphicsItem interface ──────────────────────────────────────

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0,
                      self.visual_width  + SHADOW_OFFSET,
                      self.visual_height + SHADOW_OFFSET)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self.boundingRect(), 10, 10)
        return path

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.visual_width, self.visual_height

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(COL_SHADOW)
        painter.drawRoundedRect(QRectF(SHADOW_OFFSET, SHADOW_OFFSET, w, h), 10, 10)

        painter.setBrush(COL_BODY)
        painter.drawRoundedRect(QRectF(0, 0, w, h), 10, 10)

        painter.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        painter.setPen(QPen(COL_TEXT))
        painter.drawText(QRectF(6, 0, w - 12, h),
                         Qt.AlignmentFlag.AlignCenter, self._space.name)

        pen = QPen(COL_BORDER_SEL if self.isSelected() else COL_BORDER)
        pen.setWidth(2 if self.isSelected() else 1)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(0, 0, w - 1, h - 1), 10, 10)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            scene = self.scene()
            if scene is not None and getattr(scene, "snap_enabled", False):
                value = scene.snap_point(value.x(), value.y())
        elif change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.position_changed.emit(self._space.id, value.x(), value.y())
        elif change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            if value:
                self.space_selected.emit(self._space.id)
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event) -> None:
        self.space_double_clicked.emit(self._space.id)
        super().mouseDoubleClickEvent(event)

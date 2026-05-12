"""
EntityGraphicsItem — visual block representing an ERD entity.
Draggable, selectable, emits signals for controller consumption.
"""
from __future__ import annotations

from PyQt6.QtWidgets import QGraphicsObject, QGraphicsItem
from PyQt6.QtCore    import Qt, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui     import (QPainter, QColor, QPen, QFont,
                               QPainterPath, QFontMetrics)

from model.elements import Entity

# ── Layout constants ─────────────────────────────────────────────────
ENTITY_WIDTH        = 190   # minimum width; grows to fit long entity names
HEADER_HEIGHT       = 32
ROW_HEIGHT          = 22
SHADOW_OFFSET       = 4   # drop-shadow displacement; must be included in boundingRect

# ── Palette ───────────────────────────────────────────────────────────
COL_HEADER          = QColor("#2C3E50")
COL_HEADER_ALT      = QColor("#34495E")
COL_BODY            = QColor("#ECF0F1")
COL_ROW_ALT         = QColor("#DFE6E9")
COL_BORDER          = QColor("#1A252F")
COL_BORDER_SEL      = QColor("#E74C3C")
COL_PK              = QColor("#F39C12")
COL_FK              = QColor("#3498DB")
COL_TEXT_HEADER     = QColor("#FFFFFF")
COL_TEXT_BODY       = QColor("#2C3E50")
COL_TEXT_TYPE       = QColor("#7F8C8D")
COL_PLACEHOLDER     = QColor("#BDC3C7")
COL_SHADOW          = QColor(0, 0, 0, 40)


class EntityGraphicsItem(QGraphicsObject):
    """Renders an Entity and forwards interaction signals to the controller."""

    # Signals
    position_changed      = pyqtSignal(str, float, float)  # id, x, y
    entity_selected       = pyqtSignal(str)                # id
    entity_double_clicked = pyqtSignal(str)                # id
    attribute_reordered   = pyqtSignal(str, int, int)      # entity_id, from_idx, to_idx

    def __init__(self, entity: Entity, parent=None):
        super().__init__(parent)
        self._entity = entity
        # Extra height added by collision-spread layout when multiple
        # relationship endpoints land on the same left/right edge.
        self._conn_extra_h: float = 0.0

        self._drag_attr_idx:   int   = -1   # -1 = not dragging
        self._drag_current_y:  float = 0.0
        self._drag_insert_idx: int   = 0

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
            | QGraphicsItem.GraphicsItemFlag.ItemSendsScenePositionChanges
        )
        self.setPos(entity.x, entity.y)
        self.setZValue(1)

    # ── Public API ───────────────────────────────────────────────────

    @property
    def entity_id(self) -> str:
        return self._entity.id

    @property
    def entity(self) -> Entity:
        return self._entity

    @property
    def visual_width(self) -> float:
        """Minimum ENTITY_WIDTH, or wider if the entity name or any attribute requires it."""
        fm_header = QFontMetrics(QFont("Arial", 10, QFont.Weight.Bold))
        needed = fm_header.horizontalAdvance(self._entity.name) + 24  # 12 px each side

        fm_name = QFontMetrics(QFont("Arial", 9))
        fm_pk   = QFontMetrics(QFont("Arial", 9, QFont.Weight.Bold))
        fm_type = QFontMetrics(QFont("Arial", 8))
        for attr in self._entity.attributes:
            x_name  = 30 if (attr.is_primary_key or attr.is_foreign_key) else 8
            fm_n    = fm_pk if attr.is_primary_key else fm_name
            row_w   = x_name + fm_n.horizontalAdvance(attr.name) + 8 \
                      + fm_type.horizontalAdvance(attr.data_type) + 4
            needed  = max(needed, row_w)

        return max(float(ENTITY_WIDTH), float(needed))

    @property
    def visual_height(self) -> float:
        """Entity rectangle height (content + connection-margin extension),
        excluding the drop-shadow offset."""
        return self._total_height() + self._conn_extra_h

    def set_connection_extra_height(self, extra_h: float) -> None:
        """Extend the entity box downward to accommodate spread endpoints."""
        if self._conn_extra_h != extra_h:
            self.prepareGeometryChange()
            self._conn_extra_h = extra_h
            self.update()

    def update_entity(self, entity: Entity) -> None:
        """Replace the underlying data and request a repaint."""
        self._entity = entity
        self.setPos(entity.x, entity.y)
        self.prepareGeometryChange()
        self.update()

    def get_center(self) -> QPointF:
        return self.mapToScene(
            QPointF(self.visual_width / 2, self.visual_height / 2))

    # ── QGraphicsItem interface ──────────────────────────────────────

    def _total_height(self) -> float:
        n = max(1, len(self._entity.attributes))
        return HEADER_HEIGHT + n * ROW_HEIGHT

    def boundingRect(self) -> QRectF:
        # Shadow overhang must be included so Qt repaints the full dirty area
        # when the item moves, preventing ghost/artifact trails.
        return QRectF(0, 0,
                      self.visual_width  + SHADOW_OFFSET,
                      self.visual_height + SHADOW_OFFSET)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.visual_width
        h = self.visual_height

        # Drop shadow (offset must stay ≤ SHADOW_OFFSET)
        painter.fillRect(QRectF(SHADOW_OFFSET, SHADOW_OFFSET, w, h), COL_SHADOW)

        # Header
        painter.fillRect(QRectF(0, 0, w, HEADER_HEIGHT), COL_HEADER)

        # Body
        painter.fillRect(QRectF(0, HEADER_HEIGHT, w, h - HEADER_HEIGHT), COL_BODY)

        # Header / body separator
        painter.setPen(QPen(COL_BORDER))
        painter.drawLine(QPointF(0, HEADER_HEIGHT), QPointF(w, HEADER_HEIGHT))

        # Entity name
        painter.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        painter.setPen(QPen(COL_TEXT_HEADER))
        painter.drawText(
            QRectF(4, 0, w - 8, HEADER_HEIGHT),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignCenter,
            self._entity.name,
        )

        # Attributes
        attr_font = QFont("Arial", 9)
        pk_font   = QFont("Arial", 9, QFont.Weight.Bold)
        type_font = QFont("Arial", 8)

        drag_active = self._drag_attr_idx >= 0

        for i, attr in enumerate(self._entity.attributes):
            y = HEADER_HEIGHT + i * ROW_HEIGHT
            row_rect = QRectF(0, y, w, ROW_HEIGHT)

            if i % 2 == 1:
                painter.fillRect(row_rect, COL_ROW_ALT)

            # Highlight the row being dragged
            if drag_active and i == self._drag_attr_idx:
                painter.fillRect(row_rect, QColor(52, 152, 219, 70))

            # PK / FK badge
            if attr.is_primary_key:
                painter.setFont(pk_font)
                painter.setPen(QPen(COL_PK))
                painter.drawText(QRectF(4, y, 26, ROW_HEIGHT),
                                 Qt.AlignmentFlag.AlignVCenter, "PK")
                x_name = 30
            elif attr.is_foreign_key:
                painter.setFont(attr_font)
                painter.setPen(QPen(COL_FK))
                painter.drawText(QRectF(4, y, 26, ROW_HEIGHT),
                                 Qt.AlignmentFlag.AlignVCenter, "FK")
                x_name = 30
            else:
                x_name = 8

            # Attribute name
            painter.setFont(attr_font)
            painter.setPen(QPen(COL_TEXT_BODY))
            painter.drawText(
                QRectF(x_name, y, w - x_name - 60, ROW_HEIGHT),
                Qt.AlignmentFlag.AlignVCenter,
                attr.name,
            )

            # Data type (right-aligned)
            painter.setFont(type_font)
            painter.setPen(QPen(COL_TEXT_TYPE))
            painter.drawText(
                QRectF(0, y, w - 4, ROW_HEIGHT),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                attr.data_type,
            )

        # Placeholder when no attributes yet
        if not self._entity.attributes:
            painter.setFont(QFont("Arial", 9))
            painter.setPen(QPen(COL_PLACEHOLDER))
            painter.drawText(
                QRectF(0, HEADER_HEIGHT, w, ROW_HEIGHT),
                Qt.AlignmentFlag.AlignCenter,
                "(no attributes)",
            )

        # Drag feedback: ghost row + insertion line
        if drag_active and self._entity.attributes:
            painter.save()

            # Ghost row at current cursor position
            ghost_y = max(float(HEADER_HEIGHT),
                          min(self.visual_height - ROW_HEIGHT,
                              self._drag_current_y - ROW_HEIGHT / 2))
            painter.fillRect(QRectF(1, ghost_y, w - 2, ROW_HEIGHT),
                             QColor(52, 152, 219, 40))
            attr = self._entity.attributes[self._drag_attr_idx]
            painter.setFont(QFont("Arial", 9))
            painter.setPen(QPen(QColor(52, 152, 219, 180)))
            painter.drawText(
                QRectF(8, ghost_y, w - 16, ROW_HEIGHT),
                Qt.AlignmentFlag.AlignVCenter,
                attr.name,
            )

            # Insertion line with arrow tips
            ins_y = HEADER_HEIGHT + self._drag_insert_idx * ROW_HEIGHT
            ins_pen = QPen(QColor("#3498DB"))
            ins_pen.setWidth(2)
            painter.setPen(ins_pen)
            painter.drawLine(QPointF(8, ins_y), QPointF(w - 8, ins_y))

            painter.setBrush(QColor("#3498DB"))
            painter.setPen(Qt.PenStyle.NoPen)
            for tip_x, sign in ((4, 1), (w - 4, -1)):
                tri = QPainterPath()
                tri.moveTo(tip_x, ins_y)
                tri.lineTo(tip_x + sign * 6, ins_y - 4)
                tri.lineTo(tip_x + sign * 6, ins_y + 4)
                tri.closeSubpath()
                painter.drawPath(tri)

            painter.restore()

        # Outer border drawn last so it always appears on top of all fills
        pen = QPen(COL_BORDER_SEL if self.isSelected() else COL_BORDER)
        pen.setWidth(2 if self.isSelected() else 1)
        painter.setPen(pen)
        painter.drawRect(QRectF(0, 0, w - 1, h - 1))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            y = event.pos().y()
            if y > HEADER_HEIGHT:
                n = len(self._entity.attributes)
                idx = int((y - HEADER_HEIGHT) / ROW_HEIGHT)
                if 0 <= idx < n:
                    self._drag_attr_idx   = idx
                    self._drag_current_y  = y
                    self._drag_insert_idx = idx
                    self.setSelected(True)
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    self.update()
                    event.accept()
                    return
        self._drag_attr_idx = -1
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_attr_idx >= 0:
            n = len(self._entity.attributes)
            y = max(float(HEADER_HEIGHT),
                    min(float(self.visual_height), event.pos().y()))
            self._drag_current_y  = y
            rel_y = y - HEADER_HEIGHT
            self._drag_insert_idx = max(
                0, min(n, int((rel_y + ROW_HEIGHT / 2) / ROW_HEIGHT)))
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_attr_idx >= 0 and event.button() == Qt.MouseButton.LeftButton:
            from_idx  = self._drag_attr_idx
            insert_at = self._drag_insert_idx
            to_idx    = insert_at if insert_at <= from_idx else insert_at - 1
            self._drag_attr_idx = -1
            self.unsetCursor()
            self.update()
            if from_idx != to_idx:
                self.attribute_reordered.emit(self._entity.id, from_idx, to_idx)
            event.accept()
            return
        self._drag_attr_idx = -1
        super().mouseReleaseEvent(event)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            # Snap to grid BEFORE the position is applied (live, during drag)
            scene = self.scene()
            if scene is not None and getattr(scene, "snap_enabled", False):
                value = scene.snap_point(value.x(), value.y())
        elif change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.position_changed.emit(self._entity.id, value.x(), value.y())
        elif change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            if value:
                self.entity_selected.emit(self._entity.id)
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event) -> None:
        self.entity_double_clicked.emit(self._entity.id)
        super().mouseDoubleClickEvent(event)

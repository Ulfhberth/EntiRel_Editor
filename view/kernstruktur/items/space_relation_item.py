"""
SpaceRelationGraphicsItem — labelled connector between two Spaces in the
Kernstruktur-Editor, with an optional directional arrowhead (dependency
constraint) per `SpaceRelation.direction`. SpaceRelation carries no
cardinality, and room-to-room relations are sparse enough that a straight
line between box borders (no collision-spread endpoint layout, no routing
toggle) is enough.
"""
from __future__ import annotations

import math

from PyQt6.QtWidgets import QGraphicsItem
from PyQt6.QtCore    import Qt, QRectF, QPointF
from PyQt6.QtGui     import (QPainter, QColor, QPen, QFont,
                               QPainterPath, QPainterPathStroker, QFontMetrics)

from model.schema.elements import SpaceRelation

COL_LINE     = QColor("#4A235A")
COL_LINE_SEL = QColor("#E74C3C")
COL_NAME     = QColor("#4A235A")

_ARROW_LENGTH = 12
_ARROW_SPREAD = 6


class SpaceRelationGraphicsItem(QGraphicsItem):
    """Renders a SpaceRelation as a labelled connector between two
    SpaceGraphicsItems."""

    def __init__(self, relation: SpaceRelation, source_item, target_item, parent=None):
        super().__init__(parent)
        self._relation     = relation
        self._source_item  = source_item
        self._target_item  = target_item
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)
        self._cached_rect: QRectF = self._compute_bounding_rect()

    @property
    def relation_id(self) -> str:
        return self._relation.id

    @property
    def relation(self) -> SpaceRelation:
        return self._relation

    def update_relation(self, relation: SpaceRelation) -> None:
        self._relation = relation
        self.prepareGeometryChange()
        self._cached_rect = self._compute_bounding_rect()
        self.update()

    def update_position(self) -> None:
        """Call whenever a connected Space has moved."""
        self.prepareGeometryChange()
        self._cached_rect = self._compute_bounding_rect()
        self.update()

    # ── Routing: straight line, border to border ──────────────────────

    def _centers(self):
        return self._source_item.get_center(), self._target_item.get_center()

    def _border_point(self, item, toward: QPointF) -> QPointF:
        pos = item.pos()
        w, h = item.visual_width, item.visual_height
        cx, cy = pos.x() + w / 2, pos.y() + h / 2
        dx, dy = toward.x() - cx, toward.y() - cy
        if dx == 0 and dy == 0:
            return QPointF(cx, cy)

        left, right = pos.x(), pos.x() + w
        top, bot    = pos.y(), pos.y() + h
        t_cands = []
        if dx != 0:
            for edge in (right, left):
                t = (edge - cx) / dx
                y = cy + t * dy
                if top <= y <= bot and t > 0:
                    t_cands.append(t)
        if dy != 0:
            for edge in (bot, top):
                t = (edge - cy) / dy
                x = cx + t * dx
                if left <= x <= right and t > 0:
                    t_cands.append(t)
        if t_cands:
            t = min(t_cands)
            return QPointF(cx + t * dx, cy + t * dy)
        return QPointF(cx, cy)

    def _waypoints(self):
        sc, tc = self._centers()
        return [self._border_point(self._source_item, tc),
                self._border_point(self._target_item, sc)]

    # ── QGraphicsItem interface ──────────────────────────────────────

    def boundingRect(self) -> QRectF:
        return self._cached_rect

    def _compute_bounding_rect(self) -> QRectF:
        pts = self._waypoints()
        xs = [p.x() for p in pts]
        ys = [p.y() for p in pts]
        name_font = QFont("Arial", 8)
        name_half = QFontMetrics(name_font).horizontalAdvance(self._relation.name) / 2 + 10
        pad = max(30, name_half + 8)
        return QRectF(min(xs) - pad, min(ys) - pad,
                      max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad)

    def shape(self) -> QPainterPath:
        pts = self._waypoints()
        path = QPainterPath()
        path.moveTo(pts[0])
        path.lineTo(pts[1])
        stroker = QPainterPathStroker()
        stroker.setWidth(10)
        return stroker.createStroke(path)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        pts = self._waypoints()
        col = COL_LINE_SEL if self.isSelected() else COL_LINE
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pen = QPen(col)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.drawLine(pts[0], pts[1])

        direction = self._relation.direction
        if direction in ("sourceToTarget", "bidirectional"):
            self._draw_arrow(painter, tip=pts[1], from_pt=pts[0], color=col)
        if direction in ("targetToSource", "bidirectional"):
            self._draw_arrow(painter, tip=pts[0], from_pt=pts[1], color=col)

        mid = QPointF((pts[0].x() + pts[1].x()) / 2, (pts[0].y() + pts[1].y()) / 2)
        name_font = QFont("Arial", 8)
        name_font.setItalic(True)
        fm     = QFontMetrics(name_font)
        text_w = fm.horizontalAdvance(self._relation.name) + 10
        text_h = fm.height()
        text_r = QRectF(mid.x() - text_w / 2, mid.y() - text_h - 4, text_w, text_h)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 160) if self._relation.name.strip()
                          else Qt.BrushStyle.NoBrush)
        painter.drawRect(text_r)

        painter.setFont(name_font)
        painter.setPen(QPen(COL_NAME))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawText(text_r, Qt.AlignmentFlag.AlignCenter, self._relation.name)

    @staticmethod
    def _draw_arrow(painter: QPainter, tip: QPointF, from_pt: QPointF, color: QColor) -> None:
        """Filled triangle at `tip`, oriented along the from_pt→tip travel
        direction — i.e. pointing into the Space the dependency targets."""
        angle = math.atan2(tip.y() - from_pt.y(), tip.x() - from_pt.x())
        back  = QPointF(tip.x() - _ARROW_LENGTH * math.cos(angle),
                        tip.y() - _ARROW_LENGTH * math.sin(angle))
        left  = QPointF(back.x() - _ARROW_SPREAD * math.sin(angle),
                        back.y() + _ARROW_SPREAD * math.cos(angle))
        right = QPointF(back.x() + _ARROW_SPREAD * math.sin(angle),
                        back.y() - _ARROW_SPREAD * math.cos(angle))

        path = QPainterPath()
        path.moveTo(tip)
        path.lineTo(left)
        path.lineTo(right)
        path.closeSubpath()

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)
        painter.restore()

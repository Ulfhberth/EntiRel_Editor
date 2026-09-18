"""
LinkGraphicsItem — straight or angled (orthogonal) connector
with crow's-foot notation.
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

from PyQt6.QtWidgets import QGraphicsItem
from PyQt6.QtCore    import Qt, QRectF, QPointF
from PyQt6.QtGui     import (QPainter, QColor, QPen, QFont,
                               QPainterPath, QPainterPathStroker,
                               QFontMetrics)

from model.schema.elements import Cardinality, Link
from view.schema.cardinality_display import cardinality_to_label, is_many, is_optional


def _segment_intersection(
    p1: QPointF, p2: QPointF,
    p3: QPointF, p4: QPointF,
) -> Optional[QPointF]:
    """Return the interior intersection of segments p1-p2 and p3-p4, or None."""
    d1x = p2.x() - p1.x();  d1y = p2.y() - p1.y()
    d2x = p4.x() - p3.x();  d2y = p4.y() - p3.y()
    denom = d1x * d2y - d1y * d2x
    if abs(denom) < 1e-9:
        return None
    dx = p3.x() - p1.x();  dy = p3.y() - p1.y()
    t = (dx * d2y - dy * d2x) / denom
    u = (dx * d1y - dy * d1x) / denom
    if 0.05 < t < 0.95 and 0.05 < u < 0.95:
        return QPointF(p1.x() + t * d1x, p1.y() + t * d1y)
    return None

COL_LINE     = QColor("#2C3E50")
COL_LINE_SEL = QColor("#E74C3C")
COL_CARD     = QColor("#C0392B")
COL_NAME     = QColor("#2C3E50")

# How far the angled elbow is offset from the midpoint when both
# entities are nearly aligned on the same axis (prevents a zero-length
# middle segment that would make the label invisible).
_MIN_ELBOW_GAP = 20.0


class LinkGraphicsItem(QGraphicsItem):
    """Renders a Link as a labelled connector with cardinality markers.
    Routing (straight/angled) is Layout-Store (C-02) data, not part of the
    Link itself, so the canvas passes it in explicitly."""

    def __init__(self, link: Link, source_item, target_item,
                 routing: str = "straight", parent=None):
        super().__init__(parent)
        self._link         = link
        self._routing      = routing
        self._source_item  = source_item
        self._target_item  = target_item

        # Pinned connection points stored as local offsets from each entity's
        # pos().  None means "compute dynamically from entity geometry".
        # Canvas sets these during collision-spread layout; they track entity
        # movement automatically because they are relative, not absolute.
        self._src_conn_local: Optional[QPointF] = None
        self._tgt_conn_local: Optional[QPointF] = None

        # Perpendicular offset (px) for parallel-bundle separation.
        self._parallel_offset: float = 0.0
        # Scene-space points where this item is the "over" line and draws a bridge.
        self._bridge_points: List[QPointF] = []

        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)

        # Bounding-rect cache — see update_position() for why this is needed.
        self._cached_rect: QRectF = self._compute_bounding_rect()

    # ── Public API ───────────────────────────────────────────────────

    @property
    def link_id(self) -> str:
        return self._link.id

    @property
    def link(self) -> Link:
        return self._link

    @property
    def routing(self) -> str:
        return self._routing

    def update_link(self, link: Link, routing: Optional[str] = None) -> None:
        self._link = link
        if routing is not None:
            self._routing = routing
        self.prepareGeometryChange()
        self._cached_rect = self._compute_bounding_rect()
        self.update()

    def update_position(self) -> None:
        """Call whenever a connected entity has moved."""
        self.prepareGeometryChange()
        self._cached_rect = self._compute_bounding_rect()
        self.update()

    def set_parallel_offset(self, offset: float) -> None:
        self._parallel_offset = offset

    def set_bridge_points(self, points: List[QPointF]) -> None:
        self._bridge_points = list(points)

    def set_connection_points(self,
                              src_local: Optional[QPointF],
                              tgt_local: Optional[QPointF]) -> None:
        """Pin endpoints as entity-local offsets (canvas calls this for
        collision spread).  Pass None to restore auto border-point mode.
        Caller must call update_position() afterwards."""
        self._src_conn_local = src_local
        self._tgt_conn_local = tgt_local

    # ── Visual-dimension helpers ─────────────────────────────────────
    # Use visual_width / visual_height when available (TypeGraphicsItem
    # exposes these without the shadow offset) so geometry computations are
    # accurate.  Fall back to boundingRect for other item types.

    @staticmethod
    def _vw(item) -> float:
        return getattr(item, "visual_width",  item.boundingRect().width())

    @staticmethod
    def _vh(item) -> float:
        return getattr(item, "visual_height", item.boundingRect().height())

    # ── Pinned-point helpers ─────────────────────────────────────────

    def _pinned_src(self) -> Optional[QPointF]:
        if self._src_conn_local is None:
            return None
        p = self._source_item.pos()
        return QPointF(p.x() + self._src_conn_local.x(),
                       p.y() + self._src_conn_local.y())

    def _pinned_tgt(self) -> Optional[QPointF]:
        if self._tgt_conn_local is None:
            return None
        p = self._target_item.pos()
        return QPointF(p.x() + self._tgt_conn_local.x(),
                       p.y() + self._tgt_conn_local.y())

    # ── Routing: shared border helpers ──────────────────────────────

    def _centers(self) -> tuple[QPointF, QPointF]:
        return self._source_item.get_center(), self._target_item.get_center()

    def _border_point(self, item, toward: QPointF) -> QPointF:
        """Straight-routing: intersect center→toward ray with item's border."""
        pos = item.pos()
        w   = self._vw(item)
        h   = self._vh(item)
        cx  = pos.x() + w / 2
        cy  = pos.y() + h / 2
        dx  = toward.x() - cx
        dy  = toward.y() - cy

        if dx == 0 and dy == 0:
            return QPointF(cx, cy)

        left, right = pos.x(), pos.x() + w
        top,  bot   = pos.y(), pos.y() + h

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

    def _border_point_side(self, item, side: str) -> QPointF:
        """Angled-routing: return the mid-point of the named side of item."""
        pos = item.pos()
        w   = self._vw(item)
        h   = self._vh(item)
        cx  = pos.x() + w / 2
        cy  = pos.y() + h / 2
        if side == "left":   return QPointF(pos.x(),     cy)
        if side == "right":  return QPointF(pos.x() + w, cy)
        if side == "top":    return QPointF(cx,           pos.y())
        if side == "bottom": return QPointF(cx,           pos.y() + h)
        return QPointF(cx, cy)

    # ── Routing: waypoint computation ────────────────────────────────

    def _straight_points(self) -> List[QPointF]:
        sc, tc = self._centers()
        src = self._pinned_src() or self._border_point(self._source_item, tc)
        tgt = self._pinned_tgt() or self._border_point(self._target_item, sc)
        return [src, tgt]

    def _angled_points(self) -> List[QPointF]:
        """
        Compute a 2-bend orthogonal path: src_exit → bend1 → bend2 → tgt_exit.

        Pinned connection points (from collision-spread layout) replace the
        default side-midpoint exits when present.
        """
        sc, tc = self._centers()
        dx = tc.x() - sc.x()
        dy = tc.y() - sc.y()

        pinned_src = self._pinned_src()
        pinned_tgt = self._pinned_tgt()

        if abs(dx) >= abs(dy):
            # Horizontal-dominant — connector runs left↔right
            src = pinned_src if pinned_src is not None else \
                  self._border_point_side(self._source_item,
                                          "right" if dx >= 0 else "left")
            tgt = pinned_tgt if pinned_tgt is not None else \
                  self._border_point_side(self._target_item,
                                          "left"  if dx >= 0 else "right")

            mid_x = (src.x() + tgt.x()) / 2
            if abs(tgt.x() - src.x()) < _MIN_ELBOW_GAP * 2:
                offset = _MIN_ELBOW_GAP * (1 if dx >= 0 else -1)
                mid_x  = src.x() + offset

            b1 = QPointF(mid_x, src.y())
            b2 = QPointF(mid_x, tgt.y())
        else:
            # Vertical-dominant — connector runs top↔bottom
            src = pinned_src if pinned_src is not None else \
                  self._border_point_side(self._source_item,
                                          "bottom" if dy >= 0 else "top")
            tgt = pinned_tgt if pinned_tgt is not None else \
                  self._border_point_side(self._target_item,
                                          "top"    if dy >= 0 else "bottom")

            mid_y = (src.y() + tgt.y()) / 2
            if abs(tgt.y() - src.y()) < _MIN_ELBOW_GAP * 2:
                offset = _MIN_ELBOW_GAP * (1 if dy >= 0 else -1)
                mid_y  = src.y() + offset

            b1 = QPointF(src.x(), mid_y)
            b2 = QPointF(tgt.x(), mid_y)

        return [src, b1, b2, tgt]

    def _apply_offset(self, pts: List[QPointF]) -> List[QPointF]:
        if self._parallel_offset == 0.0 or len(pts) < 2:
            return pts
        dx = pts[-1].x() - pts[0].x()
        dy = pts[-1].y() - pts[0].y()
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return pts
        ox = (-dy / length) * self._parallel_offset
        oy = ( dx / length) * self._parallel_offset
        return [QPointF(p.x() + ox, p.y() + oy) for p in pts]

    def _waypoints(self) -> List[QPointF]:
        if self._routing == "angled":
            pts = self._angled_points()
        else:
            pts = self._straight_points()
        return self._apply_offset(pts)

    # ── QGraphicsItem interface ──────────────────────────────────────

    def boundingRect(self) -> QRectF:
        return self._cached_rect

    def _compute_bounding_rect(self) -> QRectF:
        pts = self._waypoints()
        xs  = [p.x() for p in pts]
        ys  = [p.y() for p in pts]

        # Pad must be wide enough to contain the name label (which is
        # centered at the line midpoint and can extend beyond the endpoints).
        name_font = QFont("Arial", 8)
        name_half = QFontMetrics(name_font).horizontalAdvance(
            self._link.name) / 2 + 10
        pad = max(70, name_half + 8)

        return QRectF(
            min(xs) - pad, min(ys) - pad,
            max(xs) - min(xs) + 2 * pad,
            max(ys) - min(ys) + 2 * pad,
        )

    def shape(self) -> QPainterPath:
        """Clickable area: 10 px wide stroke around the connector path."""
        pts  = self._waypoints()
        path = QPainterPath()
        path.moveTo(pts[0])
        for p in pts[1:]:
            path.lineTo(p)

        stroker = QPainterPathStroker()
        stroker.setWidth(10)
        stroker.setCapStyle(Qt.PenCapStyle.SquareCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        return stroker.createStroke(path)

    def _draw_bridges(self, painter: QPainter) -> None:
        """Erase the 'under' line at each crossing point by painting a
        background-coloured disc, then this item's own line draws through it."""
        if not self._bridge_points:
            return
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F0F2F5"))   # matches canvas background
        for scene_pt in self._bridge_points:
            painter.drawEllipse(self.mapFromScene(scene_pt), 6.0, 6.0)
        painter.restore()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        pts      = self._waypoints()
        selected = self.isSelected()
        col      = COL_LINE_SEL if selected else COL_LINE

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # ── Bridge gaps (painted before own line so 'over' line wins) ─
        self._draw_bridges(painter)

        # ── Connector line(s) ────────────────────────────────────────
        pen = QPen(col)
        pen.setWidth(2)
        if self._routing == "angled":
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)

        path = QPainterPath()
        path.moveTo(pts[0])
        for p in pts[1:]:
            path.lineTo(p)
        painter.drawPath(path)

        # ── Link name label ─────────────────────────────────────────────
        # Place the label at the midpoint of the middle segment.
        if len(pts) >= 4:
            # Angled: midpoint of bend1 → bend2 segment
            b1, b2 = pts[1], pts[2]
            mid = QPointF((b1.x() + b2.x()) / 2, (b1.y() + b2.y()) / 2)
        else:
            mid = QPointF((pts[0].x() + pts[-1].x()) / 2,
                          (pts[0].y() + pts[-1].y()) / 2)

        name_font = QFont("Arial", 8)
        name_font.setItalic(True)
        fm      = QFontMetrics(name_font)
        text_w  = fm.horizontalAdvance(self._link.name) + 10
        text_h  = fm.height()
        text_r  = QRectF(mid.x() - text_w / 2, mid.y() - text_h - 4,
                         text_w, text_h)

        painter.setPen(Qt.PenStyle.NoPen)
        if self._link.name.strip():
            painter.setBrush(QColor(255, 255, 255, 32))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(text_r)

        painter.setFont(name_font)
        painter.setPen(QPen(COL_NAME))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawText(text_r, Qt.AlignmentFlag.AlignCenter,
                         self._link.name)

        # ── Cardinality markers ───────────────────────────────────────
        # The "toward" direction for each end is the next/previous waypoint,
        # so the marker angle aligns with the first/last segment.
        self._draw_end(painter, pts[0],  pts[1],
                       self._link.source_cardinality, col)
        self._draw_end(painter, pts[-1], pts[-2],
                       self._link.cardinality, col)

        # ── Connection endpoint drag handles ─────────────────────────
        painter.save()
        painter.setPen(QPen(QColor("#7F8C8D"), 1))
        painter.setBrush(QColor(255, 255, 255, 210))
        painter.drawEllipse(pts[0],  4.0, 4.0)
        painter.drawEllipse(pts[-1], 4.0, 4.0)
        painter.restore()

    def _draw_end(self, painter: QPainter,
                  at: QPointF, toward: QPointF,
                  cardinality: Cardinality, col: QColor) -> None:
        """Draw crow's-foot or single-bar at `at`, oriented toward `toward`."""
        angle = math.atan2(toward.y() - at.y(), toward.x() - at.x())

        pen = QPen(col)
        pen.setWidth(2)
        painter.setPen(pen)

        # Cardinality label — offset perpendicular to the line so it sits
        # clearly above/below rather than on top of the connector.
        label_dist  = 28
        perp_offset = 13   # pixels away from the line (perpendicular)
        lx = (at.x() + label_dist * math.cos(angle)
              - perp_offset * math.sin(angle))
        ly = (at.y() + label_dist * math.sin(angle)
              + perp_offset * math.cos(angle))
        painter.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        painter.setPen(QPen(COL_CARD))
        painter.drawText(QRectF(lx - 20, ly - 9, 40, 18),
                         Qt.AlignmentFlag.AlignCenter, cardinality_to_label(cardinality))

        painter.setPen(pen)
        MARK = 14

        if is_many(cardinality):
            spread = 9
            tip   = QPointF(at.x() + MARK * math.cos(angle),
                            at.y() + MARK * math.sin(angle))
            left  = QPointF(tip.x() - spread * math.sin(angle),
                            tip.y() + spread * math.cos(angle))
            right = QPointF(tip.x() + spread * math.sin(angle),
                            tip.y() - spread * math.cos(angle))
            painter.drawLine(at, left)
            painter.drawLine(at, tip)
            painter.drawLine(at, right)
        else:
            bar  = QPointF(at.x() + MARK * math.cos(angle),
                           at.y() + MARK * math.sin(angle))
            half = 9
            bl   = QPointF(bar.x() - half * math.sin(angle),
                           bar.y() + half * math.cos(angle))
            br   = QPointF(bar.x() + half * math.sin(angle),
                           bar.y() - half * math.cos(angle))
            painter.drawLine(bl, br)

        if is_optional(cardinality):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            cx = at.x() + (MARK + 10) * math.cos(angle)
            cy = at.y() + (MARK + 10) * math.sin(angle)
            painter.drawEllipse(QPointF(cx, cy), 5, 5)

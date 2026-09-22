"""
Connector-label placement shared by the Raumschema and Kernstruktur canvases.

Every connector draws its label at its own line's midpoint, so labels of
neighbouring connectors (parallel links, relations fanning out of one Space)
can land on top of each other. `resolve_label_overlaps` shifts them apart.

A connector item takes part by providing
    label_rect()                    -> Optional[QRectF]  (incl. current shift)
    label_shift_candidates()        -> List[QPointF]     (best first)
    set_label_shift(QPointF)
"""
from __future__ import annotations

import math
from typing import List, Mapping

from PyQt6.QtCore import QPointF, QRectF

# Margin that keeps neighbouring labels visibly apart.
_LABEL_MARGIN = 2.0


def label_shift_candidates(rect: QRectF, start: QPointF, end: QPointF,
                           can_flip: bool = True,
                           steps: int = 4) -> List[QPointF]:
    """Shifts to try for a label at `rect` on a connector running
    start → end, best first: the default spot, the far side of the line
    (`can_flip`), then slid along the connector — which keeps the label
    attached to its own line — also flipped."""
    cx, cy = end.x() - start.x(), end.y() - start.y()
    length = math.hypot(cx, cy)
    ux, uy = (cx / length, cy / length) if length > 1e-6 else (0.0, 1.0)
    # Slide by the label's own extent along the connector.
    step = (rect.width() if abs(cx) >= abs(cy) else rect.height()) + 4
    flip = QPointF(0.0, rect.height() + 8)

    cands = [QPointF(0.0, 0.0)]
    if can_flip:
        cands.append(flip)
    for k in range(1, steps + 1):
        for sign in (-1, 1):
            slide = QPointF(ux * sign * k * step, uy * sign * k * step)
            cands.append(slide)
            if can_flip:
                cands.append(slide + flip)
    return cands


def _overlap_area(a: QRectF, b: QRectF) -> float:
    inter = a.intersected(b)
    return 0.0 if inter.isEmpty() else inter.width() * inter.height()


def resolve_label_overlaps(items: Mapping[str, object]) -> None:
    """Shift connector labels so no two cover each other. Greedy, in id
    order: each label takes the first candidate spot free of the labels
    already placed, or the least-overlapping one. Callers must refresh each
    item's geometry afterwards (`update_position()`)."""
    for item in items.values():
        item.set_label_shift(QPointF(0.0, 0.0))

    placed: List[QRectF] = []
    for item_id in sorted(items):
        item = items[item_id]
        base = item.label_rect()
        if base is None:
            continue
        best_shift, best_rect, best_cost = QPointF(0.0, 0.0), base, None
        for shift in item.label_shift_candidates():
            rect  = base.translated(shift)
            probe = rect.adjusted(-_LABEL_MARGIN, -_LABEL_MARGIN,
                                  _LABEL_MARGIN, _LABEL_MARGIN)
            cost  = sum(_overlap_area(probe, other) for other in placed)
            if best_cost is None or cost < best_cost:
                best_shift, best_rect, best_cost = shift, rect, cost
            if cost == 0.0:
                break
        item.set_label_shift(best_shift)
        placed.append(best_rect)

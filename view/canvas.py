"""
ERDCanvas — QGraphicsView/Scene pair that manages visual items.

The canvas only knows about *visual* state.  All persistent state
lives in the model; the controller is the bridge.
"""
from __future__ import annotations

from collections import defaultdict
from enum import Enum, auto
from typing import Dict, List, Optional, Tuple

from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene, QMenu
from PyQt6.QtCore    import Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui     import QPainter, QBrush, QColor, QPen, QWheelEvent, QKeyEvent

from view.entity_item       import EntityGraphicsItem
from view.relationship_item import RelationshipGraphicsItem, _segment_intersection
from model.elements         import Entity, Relationship

# ── Collision-spread layout constants ────────────────────────────────
_CONN_MIN_SPACING  = 22   # minimum px gap between adjacent endpoints on same side
_CONN_EDGE_MARGIN  = 14   # minimum px clearance from entity corner
_HANDLE_HIT_RADIUS = 9    # scene-unit radius for drag-handle hit detection


class ToolMode(Enum):
    SELECT           = auto()
    ADD_ENTITY       = auto()
    ADD_RELATIONSHIP = auto()


class ERDScene(QGraphicsScene):
    # Grid palette
    _COL_GRID_MINOR = QColor(210, 214, 220, 160)
    _COL_GRID_MAJOR = QColor(180, 185, 195, 200)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSceneRect(-5000, -5000, 10000, 10000)
        self.snap_enabled: bool = False
        self.grid_size:    int  = 20

    # ── Snapping helper (used by EntityGraphicsItem.itemChange) ───────

    def snap_point(self, x: float, y: float) -> QPointF:
        """Round (x, y) to the nearest grid intersection."""
        g = self.grid_size
        return QPointF(round(x / g) * g, round(y / g) * g)

    # ── Grid rendering ────────────────────────────────────────────────

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        if not self.snap_enabled:
            return

        g = self.grid_size
        # Snap the exposed rect to grid boundaries so lines align perfectly
        left   = int(rect.left())   - (int(rect.left())   % g)
        top    = int(rect.top())    - (int(rect.top())    % g)
        right  = int(rect.right())  + g
        bottom = int(rect.bottom()) + g

        minor_pen = QPen(self._COL_GRID_MINOR)
        minor_pen.setWidth(0)          # cosmetic 1px regardless of zoom
        major_pen = QPen(self._COL_GRID_MAJOR)
        major_pen.setWidth(0)
        major_every = g * 5           # every 5th line is "major"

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


class ERDCanvas(QGraphicsView):
    """Manages EntityGraphicsItems and RelationshipGraphicsItems."""

    ## Cursor-Shape definition for different Tool Selection Modes
    _TOOL_CURSORS: Dict[ToolMode, Qt.CursorShape] = {
        ToolMode.SELECT:           Qt.CursorShape.ArrowCursor,
        ToolMode.ADD_ENTITY:       Qt.CursorShape.ArrowCursor,
        ToolMode.ADD_RELATIONSHIP: Qt.CursorShape.ArrowCursor,
    }

    # Tool Drag Frames possibilities for different Tool Selenction Modes
    _TOOL_DRAG_MODES: Dict[ToolMode, QGraphicsView.DragMode] = {
        ToolMode.SELECT:           QGraphicsView.DragMode.RubberBandDrag,
        ToolMode.ADD_ENTITY:       QGraphicsView.DragMode.NoDrag,
        ToolMode.ADD_RELATIONSHIP: QGraphicsView.DragMode.NoDrag,
    }

    # Signals registered at the qt-framework and consumed by the controller
    add_entity_requested       = pyqtSignal(float, float)   # x, y in scene coords
    add_relationship_requested = pyqtSignal(str, str)       # source_id, target_id
    entity_position_changed    = pyqtSignal(str, float, float)  # id, x, y  (on drop)
    entity_selected            = pyqtSignal(str)
    relationship_selected      = pyqtSignal(str)
    selection_cleared          = pyqtSignal()
    delete_requested           = pyqtSignal()
    entity_double_clicked      = pyqtSignal(str)
    relationship_routing_changed = pyqtSignal(str, str)     # rel_id, routing
    attribute_reordered        = pyqtSignal(str, int, int)  # entity_id, from_idx, to_idx

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = ERDScene(self)
        self.setScene(self._scene)

        self._tool_mode: ToolMode = ToolMode.SELECT
        self._entity_items:       Dict[str, EntityGraphicsItem]       = {}
        self._relationship_items: Dict[str, RelationshipGraphicsItem] = {}

        # For relationship drawing: id of entity clicked first
        self._rel_source: Optional[str] = None

        # Positions at the start of a drag (for undo)
        self._drag_origins: Dict[str, tuple[float, float]] = {}

        # User-defined connection-endpoint order: (entity_id, side) → [rel_id, …]
        self._conn_order: Dict[Tuple[str, str], List[str]] = {}
        # Active endpoint-handle drag (None when idle)
        self._handle_drag: Optional[dict] = None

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

        self._scene.selectionChanged.connect(self._on_selection_changed)

    # ── Tool mode ─────────────────────────────────────────────────────

    @property
    def tool_mode(self) -> ToolMode:
        return self._tool_mode

    def set_tool_mode(self, mode: ToolMode) -> None:
        self._tool_mode = mode
        self._cancel_relationship_drawing()

        self.setCursor(self._TOOL_CURSORS[mode])
        self.setDragMode(self._TOOL_DRAG_MODES[mode])

    # ── Entity item management ─────────────────────────────────────────

    def add_entity_item(self, entity: Entity) -> EntityGraphicsItem:
        item = EntityGraphicsItem(entity)
        item.position_changed.connect(self._on_item_position_changed)
        item.entity_selected.connect(self.entity_selected)
        item.entity_double_clicked.connect(self.entity_double_clicked)
        item.attribute_reordered.connect(self.attribute_reordered)
        self._entity_items[entity.id] = item
        self._scene.addItem(item)
        self._recompute_connection_layout()
        return item

    def remove_entity_item(self, entity_id: str) -> None:
        item = self._entity_items.pop(entity_id, None)
        if item:
            self._scene.removeItem(item)
            self._recompute_connection_layout()

    def update_entity_item(self, entity: Entity) -> None:
        item = self._entity_items.get(entity.id)
        if item:
            # Disconnect temporarily so the setPos inside update_entity
            # does NOT trigger another entity_position_changed → undo push loop.
            item.position_changed.disconnect(self._on_item_position_changed)
            item.update_entity(entity)
            item.position_changed.connect(self._on_item_position_changed)
            self._recompute_connection_layout()

    # ── Relationship item management ───────────────────────────────────

    def add_relationship_item(self, rel: Relationship
                               ) -> Optional[RelationshipGraphicsItem]:
        src = self._entity_items.get(rel.source_id)
        tgt = self._entity_items.get(rel.target_id)
        if src and tgt:
            item = RelationshipGraphicsItem(rel, src, tgt)
            self._relationship_items[rel.id] = item
            self._scene.addItem(item)
            self._recompute_connection_layout()
            return item
        return None

    def remove_relationship_item(self, rel_id: str) -> None:
        item = self._relationship_items.pop(rel_id, None)
        if item:
            self._scene.removeItem(item)
            self._recompute_connection_layout()

    def update_relationship_item(self, rel: Relationship) -> None:
        item = self._relationship_items.get(rel.id)
        if item:
            item.update_relationship(rel)

    def clear_all(self) -> None:
        self._scene.clear()
        self._entity_items.clear()
        self._relationship_items.clear()
        self._rel_source = None

    # ── Selection helpers ─────────────────────────────────────────────

    def get_selected_entity_ids(self) -> List[str]:
        return [i.entity_id for i in self._scene.selectedItems()
                if isinstance(i, EntityGraphicsItem)]

    def get_selected_relationship_ids(self) -> List[str]:
        return [i.relationship_id for i in self._scene.selectedItems()
                if isinstance(i, RelationshipGraphicsItem)]

    # ── Grid / snap ───────────────────────────────────────────────────

    def set_snap(self, enabled: bool, grid_size: int = 20) -> None:
        """Enable or disable snap-to-grid.  Redraws the background immediately."""
        self._scene.snap_enabled = enabled
        self._scene.grid_size    = grid_size
        self._scene.update()     # repaint background

    @property
    def snap_enabled(self) -> bool:
        return self._scene.snap_enabled

    # ── Zoom helpers ──────────────────────────────────────────────────

    def zoom_to_fit(self) -> None:
        if self._entity_items:
            rect = self._scene.itemsBoundingRect().adjusted(-50, -50, 50, 50)
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def zoom_reset(self) -> None:
        self.resetTransform()

    # ── Mouse events ──────────────────────────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self.mapToScene(event.pos())

            # Connection-endpoint drag handle (SELECT mode only)
            if self._tool_mode == ToolMode.SELECT:
                rel_item, is_src = self._find_handle_at(scene_pos)
                if rel_item is not None:
                    rel      = rel_item.relationship
                    eid      = rel.source_id if is_src else rel.target_id
                    other_id = rel.target_id if is_src else rel.source_id
                    ent_item   = self._entity_items.get(eid)
                    other_item = self._entity_items.get(other_id)
                    if ent_item and other_item:
                        side = self._exit_side_of(ent_item, other_item, rel.routing)
                        self._handle_drag = {
                            'rel_id':      rel.id,
                            'entity_id':   eid,
                            'side':        side,
                            'entity_item': ent_item,
                        }
                        cursor = (Qt.CursorShape.SizeVerCursor
                                  if side in ('left', 'right')
                                  else Qt.CursorShape.SizeHorCursor)
                        self.setCursor(cursor)
                        event.accept()
                        return

            if self._tool_mode == ToolMode.ADD_ENTITY:
                if self._scene.snap_enabled:
                    snapped = self._scene.snap_point(scene_pos.x(), scene_pos.y())
                    self.add_entity_requested.emit(snapped.x(), snapped.y())
                else:
                    self.add_entity_requested.emit(scene_pos.x(), scene_pos.y())
                return

            if self._tool_mode == ToolMode.ADD_RELATIONSHIP:
                hit = self._scene.itemAt(scene_pos, self.transform())
                # Walk up to find EntityGraphicsItem (could be a child)
                while hit and not isinstance(hit, EntityGraphicsItem):
                    hit = hit.parentItem()

                if isinstance(hit, EntityGraphicsItem):
                    if self._rel_source is None:
                        self._rel_source = hit.entity_id
                        hit.setOpacity(0.6)
                    elif self._rel_source != hit.entity_id:
                        self.add_relationship_requested.emit(
                            self._rel_source, hit.entity_id)
                        self._cancel_relationship_drawing()
                    else:
                        # Clicked same entity twice → cancel
                        self._cancel_relationship_drawing()
                else:
                    self._cancel_relationship_drawing()
                return

        super().mousePressEvent(event)

        # Record drag origins AFTER super() so Qt has already updated the
        # selection. Without this, clicking a previously-unselected entity
        # leaves _drag_origins empty → entity_position_changed is never
        # emitted on release → the model x/y is never updated → wrong
        # positions get saved to disk.
        if (event.button() == Qt.MouseButton.LeftButton
                and self._tool_mode == ToolMode.SELECT):
            self._drag_origins.clear()
            for item in self._scene.selectedItems():
                if isinstance(item, EntityGraphicsItem):
                    p = item.pos()
                    self._drag_origins[item.entity_id] = (p.x(), p.y())

    def mouseMoveEvent(self, event) -> None:
        if self._handle_drag is not None:
            scene_pos = self.mapToScene(event.pos())
            drag      = self._handle_drag
            ent_item  = drag['entity_item']
            side      = drag['side']
            pos = ent_item.pos()
            w   = ent_item.visual_width
            h   = ent_item.visual_height

            if side in ('left', 'right'):
                rank = (scene_pos.y() - pos.y()) / max(h, 1)
            else:
                rank = (scene_pos.x() - pos.x()) / max(w, 1)
            rank = max(0.0, min(1.0, rank))

            key    = (drag['entity_id'], drag['side'])
            order  = list(self._conn_order.get(key, []))
            rel_id = drag['rel_id']
            if rel_id in order and len(order) > 1:
                order.remove(rel_id)
                new_idx = max(0, min(len(order), round(rank * len(order))))
                order.insert(new_idx, rel_id)
                if order != self._conn_order.get(key):
                    self._conn_order[key] = order
                    self._recompute_connection_layout()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if (self._handle_drag is not None
                and event.button() == Qt.MouseButton.LeftButton):
            self._handle_drag = None
            # Restore tool-mode cursor
            self.setCursor(self._TOOL_CURSORS.get(self._tool_mode,
                                                   Qt.CursorShape.ArrowCursor))
            event.accept()
            return
        super().mouseReleaseEvent(event)

        if (self._tool_mode == ToolMode.SELECT
                and event.button() == Qt.MouseButton.LeftButton):
            for eid, origin in self._drag_origins.items():
                item = self._entity_items.get(eid)
                if item:
                    new_p = (item.pos().x(), item.pos().y())
                    if new_p != origin:
                        self.entity_position_changed.emit(eid, new_p[0], new_p[1])
            self._drag_origins.clear()

    def contextMenuEvent(self, event) -> None:
        """Right-click on a relationship line → quick routing toggle."""
        scene_pos = self.mapToScene(event.pos())
        hit = self._scene.itemAt(scene_pos, self.transform())

        if isinstance(hit, RelationshipGraphicsItem):
            rel = hit.relationship
            menu = QMenu(self)

            # Checkmark shows current state
            act_straight = menu.addAction("Straight")
            act_angled   = menu.addAction("Angled")
            act_straight.setCheckable(True)
            act_angled.setCheckable(True)
            act_straight.setChecked(rel.routing == "straight")
            act_angled.setChecked(rel.routing == "angled")

            chosen = menu.exec(event.globalPos())
            if chosen == act_straight and rel.routing != "straight":
                self.relationship_routing_changed.emit(rel.id, "straight")
            elif chosen == act_angled and rel.routing != "angled":
                self.relationship_routing_changed.emit(rel.id, "angled")
            return

        super().contextMenuEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_requested.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self._cancel_relationship_drawing()
            self._scene.clearSelection()
        elif event.key() == Qt.Key.Key_Space:
            self._center_on_selected()
        super().keyPressEvent(event)

    def _center_on_selected(self) -> None:
        selected = [i for i in self._scene.selectedItems()
                    if isinstance(i, EntityGraphicsItem)]
        if not selected:
            return
        if len(selected) == 1:
            self.centerOn(selected[0])
        else:
            rect = selected[0].sceneBoundingRect()
            for item in selected[1:]:
                rect = rect.united(item.sceneBoundingRect())
            self.centerOn(rect.center())

    # ── Internal helpers ──────────────────────────────────────────────

    def _on_item_position_changed(self, entity_id: str,
                                  x: float, y: float) -> None:
        """Keep relationship lines updated while dragging."""
        self._refresh_relationships_for(entity_id)

    def _refresh_relationships_for(self, entity_id: str) -> None:
        for item in self._relationship_items.values():
            rel = item.relationship
            if rel.source_id == entity_id or rel.target_id == entity_id:
                item.update_position()

    def _on_selection_changed(self) -> None:
        selected = self._scene.selectedItems()
        if not selected:
            self.selection_cleared.emit()
            return
        if len(selected) == 1:
            item = selected[0]
            if isinstance(item, EntityGraphicsItem):
                self.entity_selected.emit(item.entity_id)
            elif isinstance(item, RelationshipGraphicsItem):
                self.relationship_selected.emit(item.relationship_id)

    def _cancel_relationship_drawing(self) -> None:
        if self._rel_source:
            item = self._entity_items.get(self._rel_source)
            if item:
                item.setOpacity(1.0)
        self._rel_source = None

    # ── Connection endpoint drag handles ─────────────────────────────

    def _find_handle_at(self, scene_pos: QPointF):
        """Return (rel_item, is_source) if scene_pos is within hit radius of
        a connection endpoint, else (None, None)."""
        r2 = _HANDLE_HIT_RADIUS ** 2
        for rel_item in self._relationship_items.values():
            pts = rel_item._waypoints()
            if not pts:
                continue
            for is_src, pt in ((True, pts[0]), (False, pts[-1])):
                dx = scene_pos.x() - pt.x()
                dy = scene_pos.y() - pt.y()
                if dx * dx + dy * dy <= r2:
                    return rel_item, is_src
        return None, None

    def _get_ordered_members(self, eid: str, side: str,
                              members: list) -> list:
        """Return members in user-defined order, appending unknown items at end."""
        key = (eid, side)
        stored = self._conn_order.get(key, [])
        current_ids = {rel_id for rel_id, _ in members}
        id_map = {rel_id: (rel_id, is_src) for rel_id, is_src in members}

        ordered = [rid for rid in stored if rid in current_ids]
        ordered += sorted(rid for rid in current_ids if rid not in ordered)
        self._conn_order[key] = ordered
        return [id_map[rid] for rid in ordered]

    # ── Connection-spread layout ──────────────────────────────────────

    def _exit_side_of(self, ent_item: EntityGraphicsItem,
                      other_item: EntityGraphicsItem,
                      routing: str) -> str:
        """Return which side of ent_item the relationship exits toward other_item."""
        sc = ent_item.get_center()
        tc = other_item.get_center()
        dx = tc.x() - sc.x()
        dy = tc.y() - sc.y()

        if routing == "angled":
            if abs(dx) >= abs(dy):
                return "right" if dx >= 0 else "left"
            else:
                return "bottom" if dy >= 0 else "top"

        # Straight routing: find which face the center-to-center ray exits first
        if dx == 0 and dy == 0:
            return "right"

        pos = ent_item.pos()
        w   = ent_item.visual_width
        h   = ent_item.visual_height
        cx, cy = sc.x(), sc.y()

        best_t    = float("inf")
        best_side = "right"

        if dx > 0:
            t = (pos.x() + w - cx) / dx
            if t > 0 and t < best_t:
                best_t, best_side = t, "right"
        elif dx < 0:
            t = (pos.x() - cx) / dx
            if t > 0 and t < best_t:
                best_t, best_side = t, "left"
        if dy > 0:
            t = (pos.y() + h - cy) / dy
            if t > 0 and t < best_t:
                best_t, best_side = t, "bottom"
        elif dy < 0:
            t = (pos.y() - cy) / dy
            if t > 0 and t < best_t:
                best_t, best_side = t, "top"

        return best_side

    def _recompute_connection_layout(self) -> None:
        """Spread overlapping relationship endpoints on shared entity edges.

        When multiple relationships exit the same side of an entity they all
        default to the side's midpoint and stack on top of each other.  This
        method distributes them evenly along the edge.  If the edge is too
        short it extends the entity box downward (left/right sides) or
        horizontally (top/bottom sides, clamped to available space).

        Connection points are stored as entity-local offsets so they follow
        the entity during live drag without needing a re-run.
        """
        # ── 1. Reset previous layout ──────────────────────────────────
        for ent_item in self._entity_items.values():
            ent_item.set_connection_extra_height(0)
        for rel_item in self._relationship_items.values():
            rel_item.set_connection_points(None, None)

        if not self._relationship_items:
            return

        # ── 2. Group relationship ends by (entity_id, exit_side) ─────
        # (eid, side) → [(rel_id, is_source)]
        groups: Dict[tuple, list] = defaultdict(list)

        for rel_id, rel_item in self._relationship_items.items():
            rel      = rel_item.relationship
            src_item = self._entity_items.get(rel.source_id)
            tgt_item = self._entity_items.get(rel.target_id)
            if not src_item or not tgt_item or rel.source_id == rel.target_id:
                continue
            src_side = self._exit_side_of(src_item, tgt_item, rel.routing)
            tgt_side = self._exit_side_of(tgt_item, src_item, rel.routing)
            groups[(rel.source_id, src_side)].append((rel_id, True))
            groups[(rel.target_id, tgt_side)].append((rel_id, False))

        # ── 3. Compute spread positions for colliding groups ──────────
        new_src: Dict[str, Optional[QPointF]] = {}
        new_tgt: Dict[str, Optional[QPointF]] = {}

        for (eid, side), members in groups.items():
            if len(members) < 2:
                continue

            ent_item = self._entity_items.get(eid)
            if not ent_item:
                continue

            # Use user-defined order (falls back to rel_id sort for new items)
            members = self._get_ordered_members(eid, side, members)
            n           = len(members)
            needed_span = (n - 1) * _CONN_MIN_SPACING

            pos = ent_item.pos()
            w   = ent_item.visual_width
            h   = ent_item.visual_height  # extra_h was reset to 0 above

            if side in ("left", "right"):
                # Spread vertically; extend entity height if needed
                needed_total = needed_span + 2 * _CONN_EDGE_MARGIN
                if h < needed_total:
                    ent_item.set_connection_extra_height(needed_total - h)
                    h = ent_item.visual_height

                x_local     = 0.0 if side == "left" else w
                start_y_loc = (h - needed_span) / 2

                for i, (rel_id, is_src) in enumerate(members):
                    local_pt = QPointF(x_local,
                                       start_y_loc + i * _CONN_MIN_SPACING)
                    if is_src:
                        new_src[rel_id] = local_pt
                    else:
                        new_tgt[rel_id] = local_pt

            else:  # "top" or "bottom" — spread horizontally, clamped to width
                available = w - 2 * _CONN_EDGE_MARGIN
                if available <= 0:
                    continue
                gap         = min(_CONN_MIN_SPACING,
                                  available / max(n - 1, 1))
                y_local     = 0.0 if side == "top" else h
                start_x_loc = (w - (n - 1) * gap) / 2

                for i, (rel_id, is_src) in enumerate(members):
                    local_pt = QPointF(start_x_loc + i * gap, y_local)
                    if is_src:
                        new_src[rel_id] = local_pt
                    else:
                        new_tgt[rel_id] = local_pt

        # ── 4. Apply connection points ────────────────────────────────
        for rel_id, rel_item in self._relationship_items.items():
            rel_item.set_connection_points(new_src.get(rel_id),
                                           new_tgt.get(rel_id))

        # ── 5. Parallel offset for same-entity-pair bundles ───────────
        _PARALLEL_SPACING = 8   # px between adjacent parallel lines

        # Reset everything first so a removed relationship leaves no stale state
        for rel_item in self._relationship_items.values():
            rel_item.set_parallel_offset(0.0)
            rel_item.set_bridge_points([])
            rel_item.setZValue(0)

        pair_groups: Dict[frozenset, list] = defaultdict(list)
        for rel_id, rel_item in self._relationship_items.items():
            rel = rel_item.relationship
            pair_groups[frozenset({rel.source_id, rel.target_id})].append(rel_id)

        for rel_ids in pair_groups.values():
            rel_ids = sorted(rel_ids)   # stable order
            n = len(rel_ids)
            for i, rel_id in enumerate(rel_ids):
                offset = (i - (n - 1) / 2.0) * _PARALLEL_SPACING
                self._relationship_items[rel_id].set_parallel_offset(offset)

        # ── 6. Crossing bridge detection ──────────────────────────────
        # Need waypoints after parallel offset is applied, so trigger a
        # geometry refresh first (update_position sets the cached rect).
        for rel_item in self._relationship_items.values():
            rel_item.update_position()

        rel_ids = sorted(self._relationship_items.keys())
        for i in range(len(rel_ids)):
            for j in range(i + 1, len(rel_ids)):
                id_a, id_b = rel_ids[i], rel_ids[j]
                item_a = self._relationship_items[id_a]
                item_b = self._relationship_items[id_b]
                pts_a  = item_a._waypoints()
                pts_b  = item_b._waypoints()

                # Deterministic over/under: lexicographically larger id → over
                if id_b > id_a:
                    over_item, over_pts   = item_b, pts_b
                    under_item, under_pts = item_a, pts_a
                else:
                    over_item, over_pts   = item_a, pts_a
                    under_item, under_pts = item_b, pts_b

                crossings: List[QPointF] = list(over_item._bridge_points)
                for k in range(len(over_pts) - 1):
                    for m in range(len(under_pts) - 1):
                        pt = _segment_intersection(
                            over_pts[k], over_pts[k + 1],
                            under_pts[m], under_pts[m + 1],
                        )
                        if pt is not None:
                            crossings.append(pt)

                if crossings:
                    over_item.set_bridge_points(crossings)
                    over_item.setZValue(0.5)   # draw after the under item

        # ── 7. Final geometry refresh ─────────────────────────────────
        for rel_item in self._relationship_items.values():
            rel_item.update_position()

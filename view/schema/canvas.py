"""
SchemaCanvas — QGraphicsView/Scene pair that manages the visual items of
the Raumschema-Editor (C-03.2). The canvas only knows about *visual* state
and the Layout-Store-derived position/routing values the controller hands
it; all persistent schema state lives in the model, the controller is the
bridge (ADR-001).

Shares its zoom/pan/snap/select/drag machinery with KernstrukturCanvas via
BaseCanvas/BaseScene (view/base_canvas.py) — diagram-specific behavior is
implemented as the template methods BaseCanvas declares.
"""
from __future__ import annotations

from collections import defaultdict
from enum import Enum, auto
from typing import Dict, List, Optional, Tuple

from PyQt6.QtWidgets import QGraphicsView, QMenu
from PyQt6.QtCore    import Qt, QPointF, pyqtSignal

from view.base_canvas             import BaseScene, BaseCanvas
from view.label_layout            import resolve_label_overlaps
from view.schema.items.type_item import TypeGraphicsItem
from view.schema.items.link_item import LinkGraphicsItem, _segment_intersection
from model.schema.elements       import Link, Point, TypeDefinition

# ── Collision-spread layout constants ────────────────────────────────
_CONN_MIN_SPACING  = 22   # minimum px gap between adjacent endpoints on same side
_CONN_EDGE_MARGIN  = 14   # minimum px clearance from type-box corner
_HANDLE_HIT_RADIUS = 9    # scene-unit radius for drag-handle hit detection


class SchemaToolMode(Enum):
    SELECT   = auto()
    ADD_TYPE = auto()
    ADD_LINK = auto()


class SchemaScene(BaseScene):
    pass   # Grid logic and snap_point live in BaseScene


class SchemaCanvas(BaseCanvas):
    """Manages TypeGraphicsItems (keyed by TypeUsage id) and
    LinkGraphicsItems (keyed by Link id)."""

    _TOOL_CURSORS: Dict[SchemaToolMode, Qt.CursorShape] = {
        SchemaToolMode.SELECT:   Qt.CursorShape.ArrowCursor,
        SchemaToolMode.ADD_TYPE: Qt.CursorShape.ArrowCursor,
        SchemaToolMode.ADD_LINK: Qt.CursorShape.ArrowCursor,
    }
    _TOOL_DRAG_MODES: Dict[SchemaToolMode, QGraphicsView.DragMode] = {
        SchemaToolMode.SELECT:   QGraphicsView.DragMode.RubberBandDrag,
        SchemaToolMode.ADD_TYPE: QGraphicsView.DragMode.NoDrag,
        SchemaToolMode.ADD_LINK: QGraphicsView.DragMode.NoDrag,
    }

    # Signals (delete_requested and selection_cleared are inherited from BaseCanvas)
    add_type_requested            = pyqtSignal(float, float)
    add_link_requested            = pyqtSignal(str, str)      # source_usage_id, target_usage_id
    position_changed              = pyqtSignal(str, float, float)  # usage_id, x, y
    type_selected                 = pyqtSignal(str)           # usage_id
    link_selected                 = pyqtSignal(str)           # link_id
    type_double_clicked           = pyqtSignal(str)           # usage_id
    link_routing_changed          = pyqtSignal(str, str)      # link_id, routing
    field_reordered               = pyqtSignal(str, int, int) # type_id, from_idx, to_idx

    def __init__(self, parent=None):
        super().__init__(parent)   # sets _drag_origins, _tool_mode=None, calls _setup_view

        self._scene = SchemaScene(self)
        self.setScene(self._scene)

        self._tool_mode: SchemaToolMode = SchemaToolMode.SELECT
        self._type_items: Dict[str, TypeGraphicsItem] = {}   # usage_id -> item
        self._link_items: Dict[str, LinkGraphicsItem]  = {}   # link_id  -> item
        self._link_source: Optional[str] = None               # usage_id mid-draw

        # User-defined connection-endpoint order: (usage_id, side) → [link_id, …]
        self._conn_order: Dict[Tuple[str, str], List[str]] = {}
        # Active endpoint-handle drag (None when idle)
        self._handle_drag: Optional[dict] = None

        self._scene.selectionChanged.connect(self._on_selection_changed)

    @property
    def tool_mode(self) -> SchemaToolMode:
        return self._tool_mode

    # ── Template method implementations ───────────────────────────────

    def _cancel_active_drawing(self) -> None:
        self._cancel_link_drawing()

    def _zoom_to_fit_items(self) -> list:
        return list(self._type_items.values())

    def clear_all(self) -> None:
        self._scene.clear()
        self._type_items.clear()
        self._link_items.clear()
        self._link_source = None

    def _handle_left_press(self, raw_pos: QPointF, snapped_pos: QPointF) -> bool:
        if self._tool_mode == SchemaToolMode.SELECT:
            link_item, is_src = self._find_handle_at(raw_pos)
            if link_item is not None:
                link     = link_item.link
                uid      = link.source.id if is_src else link.target.id
                other_id = link.target.id if is_src else link.source.id
                type_item  = self._type_items.get(uid)
                other_item = self._type_items.get(other_id)
                if type_item and other_item:
                    side = self._exit_side_of(type_item, other_item, link_item.routing)
                    self._handle_drag = {
                        'link_id':   link.id,
                        'usage_id':  uid,
                        'side':      side,
                        'type_item': type_item,
                    }
                    cursor = (Qt.CursorShape.SizeVerCursor
                              if side in ('left', 'right')
                              else Qt.CursorShape.SizeHorCursor)
                    self.setCursor(cursor)
                    return True

        if self._tool_mode == SchemaToolMode.ADD_TYPE:
            self.add_type_requested.emit(snapped_pos.x(), snapped_pos.y())
            return True

        if self._tool_mode == SchemaToolMode.ADD_LINK:
            hit = self._scene.itemAt(raw_pos, self.transform())
            while hit and not isinstance(hit, TypeGraphicsItem):
                hit = hit.parentItem()
            if isinstance(hit, TypeGraphicsItem):
                if self._link_source is None:
                    self._link_source = hit.usage_id
                    hit.setOpacity(0.6)
                else:
                    # Clicking the same box again is a self link (LR-4), not
                    # a cancellation — Esc cancels.
                    self.add_link_requested.emit(self._link_source, hit.usage_id)
                    self._cancel_link_drawing()
            else:
                self._cancel_link_drawing()
            return True

        return False

    def _handle_drag_release(self) -> None:
        for uid, origin in self._drag_origins.items():
            item = self._type_items.get(uid)
            if item:
                new_p = (item.pos().x(), item.pos().y())
                if new_p != origin:
                    self.position_changed.emit(uid, new_p[0], new_p[1])

    def _apply_tool_drag_mode(self, mode: SchemaToolMode) -> None:
        self.setDragMode(self._TOOL_DRAG_MODES[mode])
        self.setCursor(self._TOOL_CURSORS[mode])

    # ── Type item management ───────────────────────────────────────────

    def add_type_item(self, usage_id: str, type_def: TypeDefinition,
                       position: Point) -> TypeGraphicsItem:
        item = TypeGraphicsItem(usage_id, type_def, position)
        item.position_changed.connect(self._on_item_position_changed)
        item.type_selected.connect(self.type_selected)
        item.type_double_clicked.connect(self.type_double_clicked)
        item.field_reordered.connect(self.field_reordered)
        self._type_items[usage_id] = item
        self._scene.addItem(item)
        self._recompute_connection_layout()
        return item

    def remove_type_item(self, usage_id: str) -> None:
        item = self._type_items.pop(usage_id, None)
        if item:
            self._scene.removeItem(item)
            self._recompute_connection_layout()

    def update_type_item(self, usage_id: str, type_def: TypeDefinition) -> None:
        item = self._type_items.get(usage_id)
        if item:
            item.update_type(type_def)
            self._recompute_connection_layout()

    def update_type_position(self, usage_id: str, x: float, y: float) -> None:
        """Programmatic reposition (undo/redo, initial load) — distinct from
        a user drag so it never re-emits `position_changed` back out."""
        item = self._type_items.get(usage_id)
        if item:
            item.position_changed.disconnect(self._on_item_position_changed)
            item.update_position(x, y)
            item.position_changed.connect(self._on_item_position_changed)
            self._refresh_links_for(usage_id)
            self._recompute_connection_layout()

    # ── Link item management ────────────────────────────────────────────

    def add_link_item(self, link: Link, routing: str
                       ) -> Optional[LinkGraphicsItem]:
        src = self._type_items.get(link.source.id)
        tgt = self._type_items.get(link.target.id)
        if src and tgt:
            item = LinkGraphicsItem(link, src, tgt, routing)
            self._link_items[link.id] = item
            self._scene.addItem(item)
            self._recompute_connection_layout()
            return item
        return None

    def remove_link_item(self, link_id: str) -> None:
        item = self._link_items.pop(link_id, None)
        if item:
            self._scene.removeItem(item)
            self._recompute_connection_layout()

    def update_link_item(self, link: Link, routing: Optional[str] = None) -> None:
        item = self._link_items.get(link.id)
        if item:
            item.update_link(link, routing)
            self._recompute_connection_layout()

    # ── Selection helpers ─────────────────────────────────────────────

    def get_selected_type_usage_ids(self) -> List[str]:
        return [i.usage_id for i in self._scene.selectedItems()
                if isinstance(i, TypeGraphicsItem)]

    def get_selected_link_ids(self) -> List[str]:
        return [i.link_id for i in self._scene.selectedItems()
                if isinstance(i, LinkGraphicsItem)]

    def has_type_item(self, usage_id: str) -> bool:
        return usage_id in self._type_items

    def has_link_item(self, link_id: str) -> bool:
        return link_id in self._link_items

    # ── Mouse events (Schema-specific overrides) ───────────────────────

    def mouseMoveEvent(self, event) -> None:
        if self._handle_drag is not None:
            scene_pos = self.mapToScene(event.pos())
            drag      = self._handle_drag
            type_item = drag['type_item']
            side      = drag['side']
            pos = type_item.pos()
            w   = type_item.visual_width
            h   = type_item.visual_height

            if side in ('left', 'right'):
                rank = (scene_pos.y() - pos.y()) / max(h, 1)
            else:
                rank = (scene_pos.x() - pos.x()) / max(w, 1)
            rank = max(0.0, min(1.0, rank))

            key     = (drag['usage_id'], drag['side'])
            order   = list(self._conn_order.get(key, []))
            link_id = drag['link_id']
            if link_id in order and len(order) > 1:
                order.remove(link_id)
                new_idx = max(0, min(len(order), round(rank * len(order))))
                order.insert(new_idx, link_id)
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
            self.setCursor(self._TOOL_CURSORS.get(self._tool_mode,
                                                   Qt.CursorShape.ArrowCursor))
            event.accept()
            return
        super().mouseReleaseEvent(event)   # BaseCanvas handles drag-release + clear

    def contextMenuEvent(self, event) -> None:
        """Right-click on a link line → quick routing toggle."""
        scene_pos = self.mapToScene(event.pos())
        hit = self._scene.itemAt(scene_pos, self.transform())

        if isinstance(hit, LinkGraphicsItem):
            menu = QMenu(self)

            act_straight = menu.addAction("Straight")
            act_angled   = menu.addAction("Angled")
            act_straight.setCheckable(True)
            act_angled.setCheckable(True)
            act_straight.setChecked(hit.routing == "straight")
            act_angled.setChecked(hit.routing == "angled")

            chosen = menu.exec(event.globalPos())
            if chosen == act_straight and hit.routing != "straight":
                self.link_routing_changed.emit(hit.link_id, "straight")
            elif chosen == act_angled and hit.routing != "angled":
                self.link_routing_changed.emit(hit.link_id, "angled")
            return

        super().contextMenuEvent(event)

    # ── Internal helpers ──────────────────────────────────────────────

    def _on_item_position_changed(self, usage_id: str,
                                  x: float, y: float) -> None:
        self._refresh_links_for(usage_id)

    def _refresh_links_for(self, usage_id: str) -> None:
        for item in self._link_items.values():
            link = item.link
            if link.source.id == usage_id or link.target.id == usage_id:
                item.update_position()

    def _on_selection_changed(self) -> None:
        selected = self._scene.selectedItems()
        if not selected:
            self.selection_cleared.emit()
            return
        if len(selected) == 1:
            item = selected[0]
            if isinstance(item, TypeGraphicsItem):
                self.type_selected.emit(item.usage_id)
            elif isinstance(item, LinkGraphicsItem):
                self.link_selected.emit(item.link_id)

    def _cancel_link_drawing(self) -> None:
        if self._link_source:
            item = self._type_items.get(self._link_source)
            if item:
                item.setOpacity(1.0)
        self._link_source = None

    # ── Connection endpoint drag handles ─────────────────────────────

    def _find_handle_at(self, scene_pos: QPointF):
        """Return (link_item, is_source) if scene_pos is within hit radius of
        a connection endpoint, else (None, None)."""
        r2 = _HANDLE_HIT_RADIUS ** 2
        for link_item in self._link_items.values():
            if link_item.is_self_link:
                continue   # a loop has no spread-order to drag (LR-4)
            pts = link_item._waypoints()
            if not pts:
                continue
            for is_src, pt in ((True, pts[0]), (False, pts[-1])):
                dx = scene_pos.x() - pt.x()
                dy = scene_pos.y() - pt.y()
                if dx * dx + dy * dy <= r2:
                    return link_item, is_src
        return None, None

    def _get_ordered_members(self, uid: str, side: str,
                              members: list) -> list:
        key = (uid, side)
        stored = self._conn_order.get(key, [])
        current_ids = {link_id for link_id, _ in members}
        id_map = {link_id: (link_id, is_src) for link_id, is_src in members}

        ordered = [rid for rid in stored if rid in current_ids]
        ordered += sorted(rid for rid in current_ids if rid not in ordered)
        self._conn_order[key] = ordered
        return [id_map[rid] for rid in ordered]

    # ── Connection-spread layout ──────────────────────────────────────

    def _exit_side_of(self, type_item: TypeGraphicsItem,
                      other_item: TypeGraphicsItem,
                      routing: str) -> str:
        sc = type_item.get_center()
        tc = other_item.get_center()
        dx = tc.x() - sc.x()
        dy = tc.y() - sc.y()

        if routing == "angled":
            if abs(dx) >= abs(dy):
                return "right" if dx >= 0 else "left"
            else:
                return "bottom" if dy >= 0 else "top"

        if dx == 0 and dy == 0:
            return "right"

        pos = type_item.pos()
        w   = type_item.visual_width
        h   = type_item.visual_height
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
        """Spread overlapping link endpoints on shared type-box edges."""
        # ── 1. Reset previous layout ──────────────────────────────────
        for type_item in self._type_items.values():
            type_item.set_connection_extra_height(0)
        for link_item in self._link_items.values():
            link_item.set_connection_points(None, None)

        if not self._link_items:
            return

        # ── 2. Group link ends by (usage_id, exit_side) ───────────────
        groups: Dict[tuple, list] = defaultdict(list)

        for link_id, link_item in self._link_items.items():
            link     = link_item.link
            src_item = self._type_items.get(link.source.id)
            tgt_item = self._type_items.get(link.target.id)
            if not src_item or not tgt_item or link.source.id == link.target.id:
                continue
            src_side = self._exit_side_of(src_item, tgt_item, link_item.routing)
            tgt_side = self._exit_side_of(tgt_item, src_item, link_item.routing)
            groups[(link.source.id, src_side)].append((link_id, True))
            groups[(link.target.id, tgt_side)].append((link_id, False))

        # ── 3. Compute spread positions for colliding groups ──────────
        new_src: Dict[str, Optional[QPointF]] = {}
        new_tgt: Dict[str, Optional[QPointF]] = {}

        for (uid, side), members in groups.items():
            if len(members) < 2:
                continue

            type_item = self._type_items.get(uid)
            if not type_item:
                continue

            members     = self._get_ordered_members(uid, side, members)
            n           = len(members)
            needed_span = (n - 1) * _CONN_MIN_SPACING

            pos = type_item.pos()
            w   = type_item.visual_width
            h   = type_item.visual_height

            if side in ("left", "right"):
                needed_total = needed_span + 2 * _CONN_EDGE_MARGIN
                if h < needed_total:
                    type_item.set_connection_extra_height(needed_total - h)
                    h = type_item.visual_height

                x_local     = 0.0 if side == "left" else w
                start_y_loc = (h - needed_span) / 2

                for i, (link_id, is_src) in enumerate(members):
                    local_pt = QPointF(x_local,
                                       start_y_loc + i * _CONN_MIN_SPACING)
                    if is_src:
                        new_src[link_id] = local_pt
                    else:
                        new_tgt[link_id] = local_pt

            else:  # "top" or "bottom"
                available = w - 2 * _CONN_EDGE_MARGIN
                if available <= 0:
                    continue
                gap         = min(_CONN_MIN_SPACING,
                                  available / max(n - 1, 1))
                y_local     = 0.0 if side == "top" else h
                start_x_loc = (w - (n - 1) * gap) / 2

                for i, (link_id, is_src) in enumerate(members):
                    local_pt = QPointF(start_x_loc + i * gap, y_local)
                    if is_src:
                        new_src[link_id] = local_pt
                    else:
                        new_tgt[link_id] = local_pt

        # ── 4. Apply connection points ────────────────────────────────
        for link_id, link_item in self._link_items.items():
            link_item.set_connection_points(new_src.get(link_id),
                                            new_tgt.get(link_id))

        # ── 5. Parallel offset for same-usage-pair bundles ─────────────
        _PARALLEL_SPACING = 8

        for link_item in self._link_items.values():
            link_item.set_parallel_offset(0.0)
            link_item.set_bridge_points([])
            link_item.setZValue(0)

        _SELF_LOOP_SPACING = 16

        pair_groups: Dict[frozenset, list] = defaultdict(list)
        for link_id, link_item in self._link_items.items():
            link = link_item.link
            pair_groups[frozenset({link.source.id, link.target.id})].append(link_id)

        for pair, link_ids in pair_groups.items():
            link_ids = sorted(link_ids)
            n = len(link_ids)
            # A self-link group's "pair" is a single usage id (LR-4): its
            # loops nest outward from the box, so the offset grows from 0
            # instead of straddling the connector's centre line.
            self_group = len(pair) == 1
            for i, link_id in enumerate(link_ids):
                offset = (i * _SELF_LOOP_SPACING if self_group
                          else (i - (n - 1) / 2.0) * _PARALLEL_SPACING)
                self._link_items[link_id].set_parallel_offset(offset)

        # ── 6. Crossing bridge detection ──────────────────────────────
        for link_item in self._link_items.values():
            link_item.update_position()

        link_ids = sorted(self._link_items.keys())
        for i in range(len(link_ids)):
            for j in range(i + 1, len(link_ids)):
                id_a, id_b = link_ids[i], link_ids[j]
                item_a = self._link_items[id_a]
                item_b = self._link_items[id_b]
                pts_a  = item_a._waypoints()
                pts_b  = item_b._waypoints()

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
                    over_item.setZValue(0.5)

        # ── 7. Keep the link labels readable ──────────────────────────
        resolve_label_overlaps(self._link_items)

        # ── 8. Final geometry refresh ─────────────────────────────────
        for link_item in self._link_items.values():
            link_item.update_position()

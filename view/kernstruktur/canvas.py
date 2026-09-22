"""
KernstrukturCanvas — QGraphicsView/Scene pair for the Kernstruktur-Editor
(C-03.1): Spaces and their SpaceRelations. Simpler than SchemaCanvas — no
collision-spread endpoint layout, since room-to-room relations are sparse.
Shares zoom/pan/snap/select/drag machinery with SchemaCanvas via
BaseCanvas/BaseScene (view/base_canvas.py).
"""
from __future__ import annotations

from enum import Enum, auto
from typing import Dict, List, Optional

from PyQt6.QtWidgets import QGraphicsView
from PyQt6.QtCore    import Qt, QPointF, pyqtSignal

from view.base_canvas                              import BaseScene, BaseCanvas
from view.label_layout                              import resolve_label_overlaps
from view.kernstruktur.items.space_item             import SpaceGraphicsItem
from view.kernstruktur.items.space_relation_item     import SpaceRelationGraphicsItem
from model.schema.elements                          import Point, Space, SpaceRelation


class KernstrukturToolMode(Enum):
    SELECT       = auto()
    ADD_SPACE    = auto()
    ADD_RELATION = auto()


class KernstrukturScene(BaseScene):
    pass   # Grid logic and snap_point live in BaseScene


class KernstrukturCanvas(BaseCanvas):
    """Manages SpaceGraphicsItems (keyed by Space id) and
    SpaceRelationGraphicsItems (keyed by SpaceRelation id)."""

    _TOOL_CURSORS: Dict[KernstrukturToolMode, Qt.CursorShape] = {
        KernstrukturToolMode.SELECT:       Qt.CursorShape.ArrowCursor,
        KernstrukturToolMode.ADD_SPACE:    Qt.CursorShape.ArrowCursor,
        KernstrukturToolMode.ADD_RELATION: Qt.CursorShape.ArrowCursor,
    }
    _TOOL_DRAG_MODES: Dict[KernstrukturToolMode, QGraphicsView.DragMode] = {
        KernstrukturToolMode.SELECT:       QGraphicsView.DragMode.RubberBandDrag,
        KernstrukturToolMode.ADD_SPACE:    QGraphicsView.DragMode.NoDrag,
        KernstrukturToolMode.ADD_RELATION: QGraphicsView.DragMode.NoDrag,
    }

    # Signals (delete_requested and selection_cleared are inherited from BaseCanvas)
    add_space_requested     = pyqtSignal(float, float)
    add_relation_requested  = pyqtSignal(str, str)      # source_space_id, target_space_id
    position_changed        = pyqtSignal(str, float, float)  # space_id, x, y
    space_selected           = pyqtSignal(str)                # space_id
    relation_selected        = pyqtSignal(str)                # relation_id
    space_double_clicked     = pyqtSignal(str)                # space_id — open/reopen its tab

    def __init__(self, parent=None):
        super().__init__(parent)

        self._scene = KernstrukturScene(self)
        self.setScene(self._scene)

        self._tool_mode: KernstrukturToolMode = KernstrukturToolMode.SELECT
        self._space_items:    Dict[str, SpaceGraphicsItem]            = {}
        self._relation_items: Dict[str, SpaceRelationGraphicsItem]    = {}
        self._relation_source: Optional[str] = None   # space_id mid-draw

        self._scene.selectionChanged.connect(self._on_selection_changed)

    @property
    def tool_mode(self) -> KernstrukturToolMode:
        return self._tool_mode

    # ── Template method implementations ───────────────────────────────

    def _cancel_active_drawing(self) -> None:
        self._cancel_relation_drawing()

    def _zoom_to_fit_items(self) -> list:
        return list(self._space_items.values())

    def clear_all(self) -> None:
        self._scene.clear()
        self._space_items.clear()
        self._relation_items.clear()
        self._relation_source = None

    def _handle_left_press(self, raw_pos: QPointF, snapped_pos: QPointF) -> bool:
        if self._tool_mode == KernstrukturToolMode.ADD_SPACE:
            self.add_space_requested.emit(snapped_pos.x(), snapped_pos.y())
            return True

        if self._tool_mode == KernstrukturToolMode.ADD_RELATION:
            hit = self._scene.itemAt(raw_pos, self.transform())
            while hit and not isinstance(hit, SpaceGraphicsItem):
                hit = hit.parentItem()
            if isinstance(hit, SpaceGraphicsItem):
                if self._relation_source is None:
                    self._relation_source = hit.space_id
                    hit.setOpacity(0.6)
                elif self._relation_source != hit.space_id:
                    self.add_relation_requested.emit(self._relation_source, hit.space_id)
                    self._cancel_relation_drawing()
                else:
                    self._cancel_relation_drawing()
            else:
                self._cancel_relation_drawing()
            return True

        return False

    def _handle_drag_release(self) -> None:
        for sid, origin in self._drag_origins.items():
            item = self._space_items.get(sid)
            if item:
                new_p = (item.pos().x(), item.pos().y())
                if new_p != origin:
                    self.position_changed.emit(sid, new_p[0], new_p[1])

    def _apply_tool_drag_mode(self, mode: KernstrukturToolMode) -> None:
        self.setDragMode(self._TOOL_DRAG_MODES[mode])
        self.setCursor(self._TOOL_CURSORS[mode])

    # ── Space item management ────────────────────────────────────────

    def add_space_item(self, space: Space, position: Point) -> SpaceGraphicsItem:
        item = SpaceGraphicsItem(space, position)
        item.position_changed.connect(self._on_item_position_changed)
        item.space_selected.connect(self.space_selected)
        item.space_double_clicked.connect(self.space_double_clicked)
        self._space_items[space.id] = item
        self._scene.addItem(item)
        return item

    def remove_space_item(self, space_id: str) -> None:
        item = self._space_items.pop(space_id, None)
        if item:
            self._scene.removeItem(item)

    def update_space_item(self, space: Space) -> None:
        item = self._space_items.get(space.id)
        if item:
            item.update_space(space)
            self._refresh_relations_for(space.id)

    def update_space_position(self, space_id: str, x: float, y: float) -> None:
        item = self._space_items.get(space_id)
        if item:
            item.position_changed.disconnect(self._on_item_position_changed)
            item.update_position(x, y)
            item.position_changed.connect(self._on_item_position_changed)
            self._refresh_relations_for(space_id)

    # ── Relation item management ──────────────────────────────────────

    def add_relation_item(self, relation: SpaceRelation) -> Optional[SpaceRelationGraphicsItem]:
        src = self._space_items.get(relation.source.id)
        tgt = self._space_items.get(relation.target.id)
        if src and tgt:
            item = SpaceRelationGraphicsItem(relation, src, tgt)
            self._relation_items[relation.id] = item
            self._scene.addItem(item)
            self._relayout_labels()
            return item
        return None

    def remove_relation_item(self, relation_id: str) -> None:
        item = self._relation_items.pop(relation_id, None)
        if item:
            self._scene.removeItem(item)
            self._relayout_labels()

    def update_relation_item(self, relation: SpaceRelation) -> None:
        item = self._relation_items.get(relation.id)
        if item:
            item.update_relation(relation)
            self._relayout_labels()

    # ── Selection helpers ─────────────────────────────────────────────

    def get_selected_space_ids(self) -> List[str]:
        return [i.space_id for i in self._scene.selectedItems()
                if isinstance(i, SpaceGraphicsItem)]

    def get_selected_relation_ids(self) -> List[str]:
        return [i.relation_id for i in self._scene.selectedItems()
                if isinstance(i, SpaceRelationGraphicsItem)]

    # ── Internal helpers ──────────────────────────────────────────────

    def _on_item_position_changed(self, space_id: str, x: float, y: float) -> None:
        self._refresh_relations_for(space_id)

    def _refresh_relations_for(self, space_id: str) -> None:
        # A moved or resized Space shifts its relations' labels, which can
        # in turn collide with (or free up) those of any other relation.
        self._relayout_labels()

    def _relayout_labels(self) -> None:
        """Keep relation labels from covering each other (their lines all run
        border to border, so labels of relations fanning out of one Space
        easily collide), then refresh every relation's geometry."""
        resolve_label_overlaps(self._relation_items)
        for item in self._relation_items.values():
            item.update_position()

    def _on_selection_changed(self) -> None:
        selected = self._scene.selectedItems()
        if not selected:
            self.selection_cleared.emit()
            return
        if len(selected) == 1:
            item = selected[0]
            if isinstance(item, SpaceGraphicsItem):
                self.space_selected.emit(item.space_id)
            elif isinstance(item, SpaceRelationGraphicsItem):
                self.relation_selected.emit(item.relation_id)

    def _cancel_relation_drawing(self) -> None:
        if self._relation_source:
            item = self._space_items.get(self._relation_source)
            if item:
                item.setOpacity(1.0)
        self._relation_source = None

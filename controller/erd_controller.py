"""
ERDController — the glue between ERDModel and MainWindow.

Responsibilities:
  • Connect model signals → view updates
  • Connect view signals  → model commands (via QUndoStack)
  • Handle file I/O (save / open / export PNG)
"""
from __future__ import annotations

import json
from copy import deepcopy
from typing import Optional

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtGui  import QUndoStack, QImage, QPainter

from model.erd_model import ERDModel
from model.elements  import Entity, Attribute, Relationship
from view.main_window import MainWindow
from view.canvas      import ToolMode
from controller.commands import (
    AddEntityCommand, RemoveEntityCommand, MoveEntityCommand,
    RenameEntityCommand, AddAttributeCommand, RemoveAttributeCommand,
    ReorderAttributeCommand, AddRelationshipCommand, RemoveRelationshipCommand,
)


class ERDController(QObject):

    def __init__(self, model: ERDModel, view: MainWindow, parent=None):
        super().__init__(parent)
        self._model        = model
        self._view         = view
        self._undo         = QUndoStack(self)
        self._current_file: Optional[str] = None

        self._wire_model()
        self._wire_view()
        self._wire_undo()

    # ── Signal wiring ─────────────────────────────────────────────────

    def _wire_model(self) -> None:
        m = self._model
        m.entity_added.connect(self._on_entity_added)
        m.entity_removed.connect(self._on_entity_removed)
        m.entity_changed.connect(self._on_entity_changed)
        m.relationship_added.connect(self._on_rel_added)
        m.relationship_removed.connect(self._on_rel_removed)
        m.relationship_changed.connect(self._on_rel_changed)
        m.model_cleared.connect(self._on_model_cleared)

    def _wire_view(self) -> None:
        c = self._view.canvas
        p = self._view.properties

        # Canvas → controller
        c.add_entity_requested.connect(self._req_add_entity)
        c.add_relationship_requested.connect(self._req_add_rel)
        c.entity_position_changed.connect(self._req_move_entity)
        c.entity_selected.connect(self._on_canvas_entity_selected)
        c.relationship_selected.connect(self._on_canvas_rel_selected)
        c.selection_cleared.connect(self._view.properties.show_nothing)
        c.delete_requested.connect(self._req_delete)
        c.entity_double_clicked.connect(self._on_canvas_entity_selected)
        c.relationship_routing_changed.connect(self._req_change_routing)

        # Properties → controller
        p.entity_name_changed.connect(self._req_rename_entity)
        p.attribute_added.connect(self._req_add_attr)
        p.attribute_removed.connect(self._req_remove_attr)
        c.attribute_reordered.connect(self._req_reorder_attr)
        p.attribute_changed.connect(self._req_change_attr)
        p.relationship_name_changed.connect(self._req_rename_rel)
        p.relationship_card_changed.connect(self._req_change_card)
        p.relationship_routing_changed.connect(self._req_change_routing)

        # Menu / toolbar → controller
        v = self._view
        v.act_new.triggered.connect(self._do_new)
        v.act_open.triggered.connect(self._do_open)
        v.act_save.triggered.connect(self._do_save)
        v.act_save_as.triggered.connect(self._do_save_as)
        v.act_export.triggered.connect(self._do_export_png)
        v.act_delete.triggered.connect(self._req_delete)
        v.act_zoom_fit.triggered.connect(c.zoom_to_fit)
        v.act_zoom_reset.triggered.connect(c.zoom_reset)
        v.act_zoom_in.triggered.connect(lambda: c.scale(1.2, 1.2))
        v.act_zoom_out.triggered.connect(lambda: c.scale(1 / 1.2, 1 / 1.2))
        v.act_snap_grid.toggled.connect(self._on_snap_toggled)
        v._grid_size_combo.currentIndexChanged.connect(self._on_grid_size_changed)

    def _wire_undo(self) -> None:
        # Bound methods (not lambdas) keep a hard reference to self,
        # preventing PyQt6 from garbage-collecting the controller while
        # the signals are still connected.
        self._undo.canUndoChanged.connect(self._on_can_undo_changed)
        self._undo.canRedoChanged.connect(self._on_can_redo_changed)
        self._undo.undoTextChanged.connect(self._on_undo_text_changed)
        self._undo.redoTextChanged.connect(self._on_redo_text_changed)
        self._view.act_undo.triggered.connect(self._undo.undo)
        self._view.act_redo.triggered.connect(self._undo.redo)

    # ── Model → View handlers ─────────────────────────────────────────

    def _on_entity_added(self, eid: str) -> None:
        e = self._model.get_entity(eid)
        if e:
            self._view.canvas.add_entity_item(e)
            self._update_counts()
            self._view.set_status(f"Entity '{e.name}' added.")

    def _on_entity_removed(self, eid: str) -> None:
        self._view.canvas.remove_entity_item(eid)
        self._update_counts()

    def _on_entity_changed(self, eid: str) -> None:
        e = self._model.get_entity(eid)
        if e:
            self._view.canvas.update_entity_item(e)

    def _on_rel_added(self, rid: str) -> None:
        r = self._model.get_relationship(rid)
        if r:
            self._view.canvas.add_relationship_item(r)
            self._update_counts()
            self._view.set_status(f"Relationship '{r.name}' added.")

    def _on_rel_removed(self, rid: str) -> None:
        self._view.canvas.remove_relationship_item(rid)
        self._update_counts()

    def _on_rel_changed(self, rid: str) -> None:
        r = self._model.get_relationship(rid)
        if r:
            self._view.canvas.update_relationship_item(r)

    def _on_model_cleared(self) -> None:
        self._view.canvas.clear_all()
        self._view.properties.show_nothing()
        self._update_counts()

    # ── Canvas / Properties → Model handlers ─────────────────────────

    def _req_add_entity(self, x: float, y: float) -> None:
        entity = Entity(name="NewEntity", x=x, y=y)
        self._undo.push(AddEntityCommand(self._model, entity))
        # Auto-switch back to Select tool after placing
        self._view.activate_tool(ToolMode.SELECT)

    def _req_add_rel(self, src_id: str, tgt_id: str) -> None:
        src = self._model.get_entity(src_id)
        tgt = self._model.get_entity(tgt_id)
        if src and tgt:
            rel = Relationship(
                name=f"{src.name}_has_{tgt.name}",
                source_id=src_id,
                target_id=tgt_id,
            )
            self._undo.push(AddRelationshipCommand(self._model, rel))

    def _req_move_entity(self, eid: str, x: float, y: float) -> None:
        e = self._model.get_entity(eid)
        if e and (e.x, e.y) != (x, y):
            self._undo.push(
                MoveEntityCommand(self._model, eid, (e.x, e.y), (x, y)))

    def _req_rename_entity(self, eid: str, name: str) -> None:
        e = self._model.get_entity(eid)
        if e and e.name != name:
            self._undo.push(
                RenameEntityCommand(self._model, eid, e.name, name))

    def _req_delete(self) -> None:
        eids = self._view.canvas.get_selected_entity_ids()
        rids = self._view.canvas.get_selected_relationship_ids()
        for eid in eids:
            self._undo.push(RemoveEntityCommand(self._model, eid))
        for rid in rids:
            self._undo.push(RemoveRelationshipCommand(self._model, rid))
        if eids or rids:
            self._view.properties.show_nothing()

    def _req_add_attr(self, eid: str) -> None:
        e = self._model.get_entity(eid)
        if not e:
            return
        first = not e.attributes
        attr  = Attribute(
            name      = "id" if first else f"attr{len(e.attributes) + 1}",
            data_type = "INTEGER" if first else "VARCHAR",
            is_primary_key = first,
            is_nullable    = not first,
        )
        self._undo.push(AddAttributeCommand(self._model, eid, attr))
        updated = self._model.get_entity(eid)
        if updated:
            self._view.properties.show_entity(updated)

    def _req_reorder_attr(self, eid: str, from_idx: int, to_idx: int) -> None:
        e = self._model.get_entity(eid)
        if not e:
            return
        self._undo.push(ReorderAttributeCommand(self._model, eid, from_idx, to_idx))
        updated = self._model.get_entity(eid)
        if updated:
            self._view.properties.show_entity(updated)

    def _req_remove_attr(self, eid: str, attr_id: str) -> None:
        self._undo.push(RemoveAttributeCommand(self._model, eid, attr_id))
        updated = self._model.get_entity(eid)
        if updated:
            self._view.properties.show_entity(updated)

    def _req_change_attr(self, eid: str, attr_id: str,
                          name: str, data_type: str,
                          is_pk: bool, is_fk: bool, is_nullable: bool) -> None:
        """Apply attribute field edits directly (no separate undo step per keystroke)."""
        e = self._model.get_entity(eid)
        if not e:
            return
        attr = next((a for a in e.attributes if a.id == attr_id), None)
        if attr is None:
            return
        changed = (attr.name != name or attr.data_type != data_type
                   or attr.is_primary_key != is_pk
                   or attr.is_foreign_key != is_fk
                   or attr.is_nullable != is_nullable)
        if changed:
            attr.name           = name
            attr.data_type      = data_type
            attr.is_primary_key = is_pk
            attr.is_foreign_key = is_fk
            attr.is_nullable    = is_nullable
            self._model.update_entity(e)

    def _req_rename_rel(self, rid: str, name: str) -> None:
        r = self._model.get_relationship(rid)
        if r and r.name != name:
            r.name = name
            self._model.update_relationship(r)

    def _req_change_card(self, rid: str, src: str, tgt: str) -> None:
        r = self._model.get_relationship(rid)
        if r and (r.source_cardinality != src or r.target_cardinality != tgt):
            r.source_cardinality = src
            r.target_cardinality = tgt
            self._model.update_relationship(r)

    def _req_change_routing(self, rid: str, routing: str) -> None:
        r = self._model.get_relationship(rid)
        if r and r.routing != routing:
            r.routing = routing
            self._model.update_relationship(r)

    def _on_canvas_entity_selected(self, eid: str) -> None:
        e = self._model.get_entity(eid)
        if e:
            self._view.properties.show_entity(e)

    def _on_canvas_rel_selected(self, rid: str) -> None:
        r = self._model.get_relationship(rid)
        if r:
            self._view.properties.show_relationship(r)

    # ── File I/O ──────────────────────────────────────────────────────

    def _do_new(self) -> None:
        if not self._undo.isClean():
            choice = self._view.ask_save_before_close()
            if choice == "save" and not self._do_save():
                return
            if choice == "cancel":
                return
        self._model.clear()
        self._undo.clear()
        self._current_file = None
        self._view.setWindowTitle("ERD Editor – New Diagram")
        self._view.set_status("New diagram created.")

    def _do_save(self) -> bool:
        if self._current_file:
            return self._write_file(self._current_file)
        return self._do_save_as()

    def _do_save_as(self) -> bool:
        path = self._view.get_save_path()
        if not path:
            return False
        if not path.endswith(".erd"):
            path += ".erd"
        return self._write_file(path)

    def _write_file(self, path: str) -> bool:
        try:
            data = {
                "entities": [
                    {
                        "id": e.id, "name": e.name, "x": e.x, "y": e.y,
                        "attributes": [
                            {"id": a.id, "name": a.name,
                             "data_type": a.data_type,
                             "is_primary_key": a.is_primary_key,
                             "is_foreign_key":  a.is_foreign_key,
                             "is_nullable":     a.is_nullable}
                            for a in e.attributes
                        ],
                    }
                    for e in self._model.get_all_entities()
                ],
                "relationships": [
                    {
                        "id": r.id, "name": r.name,
                        "source_id": r.source_id, "target_id": r.target_id,
                        "source_cardinality": r.source_cardinality,
                        "target_cardinality": r.target_cardinality,
                        "routing": r.routing,
                    }
                    for r in self._model.get_all_relationships()
                ],
            }
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
            self._current_file = path
            self._undo.setClean()
            self._view.setWindowTitle(f"ERD Editor – {path}")
            self._view.set_status(f"Saved: {path}")
            return True
        except Exception as exc:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self._view, "Save Error", str(exc))
            return False

    def _do_open(self) -> None:
        path = self._view.get_open_path()
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)

            self._model.clear()
            self._undo.clear()

            for ed in data.get("entities", []):
                e = Entity(
                    id=ed["id"], name=ed["name"],
                    x=ed["x"], y=ed["y"],
                    attributes=[
                        Attribute(
                            id=a["id"], name=a["name"],
                            data_type=a["data_type"],
                            is_primary_key=a.get("is_primary_key", False),
                            is_foreign_key=a.get("is_foreign_key", False),
                            is_nullable   =a.get("is_nullable",    True),
                        )
                        for a in ed.get("attributes", [])
                    ],
                )
                self._model.add_entity(e)

            for rd in data.get("relationships", []):
                r = Relationship(
                    id=rd["id"], name=rd["name"],
                    source_id=rd["source_id"], target_id=rd["target_id"],
                    source_cardinality=rd.get("source_cardinality", "1"),
                    target_cardinality=rd.get("target_cardinality", "N"),
                    routing=rd.get("routing", "straight"),
                )
                self._model.add_relationship(r)

            self._current_file = path
            self._view.setWindowTitle(f"ERD Editor – {path}")
            self._view.set_status(f"Opened: {path}")
            QTimer.singleShot(50, self._view.canvas.zoom_to_fit)
        except Exception as exc:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self._view, "Open Error", str(exc))

    def _do_export_png(self) -> None:
        path = self._view.get_export_path()
        if not path:
            return
        if not path.endswith(".png"):
            path += ".png"
        try:
            scene = self._view.canvas.scene()
            src   = scene.itemsBoundingRect().adjusted(-20, -20, 20, 20)
            img   = QImage(int(src.width() * 2), int(src.height() * 2),
                           QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(0xFFFFFFFF)
            painter = QPainter(img)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            scene.render(painter, source=src)
            painter.end()
            img.save(path)
            self._view.set_status(f"Exported: {path}")
        except Exception as exc:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self._view, "Export Error", str(exc))

    # ── Misc helpers ──────────────────────────────────────────────────

    # Individual slots so _wire_undo connects bound methods, not lambdas.
    def _on_can_undo_changed(self, _: bool)  -> None: self._sync_undo_state()
    def _on_can_redo_changed(self, _: bool)  -> None: self._sync_undo_state()
    def _on_undo_text_changed(self, _: str)  -> None: self._sync_undo_state()
    def _on_redo_text_changed(self, _: str)  -> None: self._sync_undo_state()

    def _sync_undo_state(self) -> None:
        # Guard against RuntimeError during Qt shutdown, when the C++ side
        # of QUndoStack may already be deleted before all signals are drained.
        try:
            self._view.set_undo_redo_state(
                self._undo.canUndo(), self._undo.canRedo(),
                self._undo.undoText(), self._undo.redoText(),
            )
            self._update_counts()
        except RuntimeError:
            pass

    def _update_counts(self) -> None:
        self._view.update_counts(
            len(self._model.get_all_entities()),
            len(self._model.get_all_relationships()),
        )

    def _on_snap_toggled(self, enabled: bool) -> None:
        self._view.canvas.set_snap(enabled, self._view.selected_grid_size)
        self._view.set_status(
            f"Snap to grid {'on' if enabled else 'off'}"
            + (f" ({self._view.selected_grid_size} px)" if enabled else "")
        )

    def _on_grid_size_changed(self, _index: int) -> None:
        if self._view.canvas.snap_enabled:
            self._view.canvas.set_snap(True, self._view.selected_grid_size)
            self._view.set_status(f"Grid size: {self._view.selected_grid_size} px")

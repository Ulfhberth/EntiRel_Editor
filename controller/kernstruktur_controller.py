"""
KernstrukturController — the glue between SchemaEditorModel and the
KernstrukturPane for the Kernstruktur-Editor (C-03.1): Spaces and their
SpaceRelations. One instance exists for the app's lifetime (the
Kernstruktur tab is permanent, unlike Space tabs).

Tab lifecycle (opening/closing/reopening a Space's Schema-Editor tab when
Spaces are created/removed, or its box is double-clicked) is
AppController's job, not this controller's — this one only owns Space/
SpaceRelation CRUD.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject
from PyQt6.QtGui  import QUndoStack

from model.schema.schema_editor_model import SchemaEditorModel
from model.schema.elements import Point, Space, SpaceRelation
from model.register.types import ElementRef
from view.kernstruktur.pane import KernstrukturPane
from view.kernstruktur.canvas import KernstrukturToolMode
from controller.commands import (
    CreateSpaceCommand, DeleteSpaceCommand, EditSpaceCommand,
    CreateSpaceRelationCommand, DeleteSpaceRelationCommand, EditSpaceRelationCommand,
    MoveElementCommand,
)


class KernstrukturController(QObject):

    def __init__(self, model: SchemaEditorModel, pane: KernstrukturPane,
                 undo: QUndoStack, parent=None):
        super().__init__(parent)
        self._model = model
        self._pane  = pane
        self._undo  = undo

        self._wire_model()
        self._wire_view()

    # ── Signal wiring ─────────────────────────────────────────────────

    def _wire_model(self) -> None:
        m = self._model
        m.space_added.connect(self._on_space_added)
        m.space_removed.connect(self._on_space_removed)
        m.space_changed.connect(self._on_space_changed)
        m.space_relation_added.connect(self._on_relation_added)
        m.space_relation_removed.connect(self._on_relation_removed)
        m.space_relation_changed.connect(self._on_relation_changed)
        m.position_changed.connect(self._on_position_changed)
        m.model_cleared.connect(self._on_model_cleared)

    def _wire_view(self) -> None:
        c = self._pane.canvas
        p = self._pane.properties

        c.add_space_requested.connect(self._req_add_space)
        c.add_relation_requested.connect(self._req_add_relation)
        c.position_changed.connect(self._req_move_space)
        c.space_selected.connect(self._on_canvas_space_selected)
        c.relation_selected.connect(self._on_canvas_relation_selected)
        c.selection_cleared.connect(p.show_nothing)
        c.delete_requested.connect(self._req_delete)

        p.space_name_changed.connect(self._req_rename_space)
        p.space_description_changed.connect(self._req_describe_space)
        p.relation_name_changed.connect(self._req_rename_relation)
        p.relation_description_changed.connect(self._req_describe_relation)
        p.relation_direction_changed.connect(self._req_change_direction)

    # ── Model → View handlers ─────────────────────────────────────────

    def _on_space_added(self, space_id: str) -> None:
        space = self._model.get_space(space_id)
        if not space:
            return
        pos = self._model.get_position(space_id)
        self._pane.canvas.add_space_item(space, pos)
        self._update_counts()

    def _on_space_removed(self, space_id: str) -> None:
        self._pane.canvas.remove_space_item(space_id)
        self._update_counts()

    def _on_space_changed(self, space_id: str) -> None:
        space = self._model.get_space(space_id)
        if space:
            self._pane.canvas.update_space_item(space)

    def _on_relation_added(self, relation_id: str) -> None:
        r = self._model.get_space_relation(relation_id)
        if r:
            self._pane.canvas.add_relation_item(r)
            self._update_counts()
            self._pane.set_status(f"Space Relation '{r.name}' added.")

    def _on_relation_removed(self, relation_id: str) -> None:
        self._pane.canvas.remove_relation_item(relation_id)
        self._update_counts()

    def _on_relation_changed(self, relation_id: str) -> None:
        r = self._model.get_space_relation(relation_id)
        if r:
            self._pane.canvas.update_relation_item(r)

    def _on_position_changed(self, element_id: str) -> None:
        if self._model.get_space(element_id) is None:
            return
        pos = self._model.get_position(element_id)
        self._pane.canvas.update_space_position(element_id, pos.x, pos.y)

    def _on_model_cleared(self) -> None:
        self._pane.canvas.clear_all()
        self._pane.properties.show_nothing()
        self._update_counts()

    # ── Canvas / Properties → Model handlers ─────────────────────────

    def _req_add_space(self, x: float, y: float) -> None:
        space = Space(name="NewSpace", description="")
        self._undo.push(CreateSpaceCommand(self._model, space, Point(x, y)))
        self._pane.activate_tool(KernstrukturToolMode.SELECT)

    def _req_add_relation(self, src_space_id: str, tgt_space_id: str) -> None:
        if not self.is_relation_permitted(src_space_id, tgt_space_id):
            self._pane.set_status("Space Relation rejected: endpoints must be "
                                  "distinct Spaces without an existing relation.")
            return
        src = self._model.get_space(src_space_id)
        tgt = self._model.get_space(tgt_space_id)
        relation = SpaceRelation(
            name=f"{src.name}_to_{tgt.name}",
            source=ElementRef(id=src_space_id, name=src.name),
            target=ElementRef(id=tgt_space_id, name=tgt.name),
        )
        self._undo.push(CreateSpaceRelationCommand(self._model, relation))

    def is_relation_permitted(self, source_space_id: str, target_space_id: str) -> bool:
        if source_space_id == target_space_id:
            return False
        if not (self._model.get_space(source_space_id)
                and self._model.get_space(target_space_id)):
            return False
        for r in self._model.get_relations_for_space(source_space_id):
            if {r.source.id, r.target.id} == {source_space_id, target_space_id}:
                return False   # exact duplicate
        return True

    def _req_move_space(self, space_id: str, x: float, y: float) -> None:
        old = self._model.get_position(space_id)
        if (old.x, old.y) != (x, y):
            self._undo.push(MoveElementCommand(self._model, space_id, (old.x, old.y), (x, y)))

    def _req_rename_space(self, space_id: str, name: str) -> None:
        s = self._model.get_space(space_id)
        if s and s.name != name:
            self._undo.push(EditSpaceCommand(self._model, space_id, name, s.description))

    def _req_describe_space(self, space_id: str, description: str) -> None:
        s = self._model.get_space(space_id)
        if s and s.description != description:
            self._undo.push(EditSpaceCommand(self._model, space_id, s.name, description))

    def _req_delete(self) -> None:
        space_ids    = self._pane.canvas.get_selected_space_ids()
        relation_ids = self._pane.canvas.get_selected_relation_ids()
        if not space_ids and not relation_ids:
            return

        blocked = [sid for sid in space_ids if not self._model.can_delete_space(sid)]
        if blocked:
            names = ", ".join(self._model.get_space(sid).name for sid in blocked)
            self._pane.set_status(
                f"Cannot delete Space(s) still containing Types or Relations: {names}")
            return

        to_delete_relations = set(relation_ids)
        for sid in space_ids:
            for r in self._model.get_relations_for_space(sid):
                to_delete_relations.add(r.id)

        self._undo.beginMacro("Delete Selection")
        for rid in to_delete_relations:
            self._undo.push(DeleteSpaceRelationCommand(self._model, rid))
        for sid in space_ids:
            self._undo.push(DeleteSpaceCommand(self._model, sid))
        self._undo.endMacro()
        self._pane.properties.show_nothing()

    def _req_rename_relation(self, relation_id: str, name: str) -> None:
        r = self._model.get_space_relation(relation_id)
        if r and r.name != name:
            self._undo.push(EditSpaceRelationCommand(
                self._model, relation_id, name, r.description, r.direction))

    def _req_describe_relation(self, relation_id: str, description: str) -> None:
        r = self._model.get_space_relation(relation_id)
        if r and r.description != description:
            self._undo.push(EditSpaceRelationCommand(
                self._model, relation_id, r.name, description, r.direction))

    def _req_change_direction(self, relation_id: str, direction: str) -> None:
        r = self._model.get_space_relation(relation_id)
        if r and r.direction != direction:
            self._undo.push(EditSpaceRelationCommand(
                self._model, relation_id, r.name, r.description, direction))

    def _on_canvas_space_selected(self, space_id: str) -> None:
        s = self._model.get_space(space_id)
        if s:
            self._pane.properties.show_space(s)

    def _on_canvas_relation_selected(self, relation_id: str) -> None:
        r = self._model.get_space_relation(relation_id)
        if r:
            self._pane.properties.show_relation(r)

    # ── Misc helpers ──────────────────────────────────────────────────

    def _update_counts(self) -> None:
        self._pane.update_counts(
            len(self._model.get_all_spaces()),
            len(self._model.get_all_space_relations()),
        )

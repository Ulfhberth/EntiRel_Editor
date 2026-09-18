"""
SchemaEditorController — the glue between SchemaEditorModel and one Space's
SchemaPane for the Raumschema-Editor (C-03.2). One instance exists per open
Space tab (R-03.12: C-03.2 always works in the context of exactly one
existing Space) — see AppController for how instances are created/torn
down as tabs open/close.

Responsibilities:
  • Connect model signals → view updates, filtered to this controller's own
    Space (the model's signals are global — every open controller sees
    every Space's events and must ignore what isn't its own)
  • Connect view signals  → model commands (via QUndoStack), composing
    compound user gestures from the spec's granular SchemaCommand-shaped
    QUndoCommand classes with beginMacro/endMacro
  • isLinkPermitted() — the local pre-check required by R-03.6

File I/O and PNG export are owned by main.py/AppController, not this
controller — see SaveLoadManager for the C-04-gated save/load flow.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject
from PyQt6.QtGui  import QUndoStack

from model.schema.schema_editor_model import SchemaEditorModel
from model.schema.elements  import DataType, Field, Link, Point, TypeDefinition, TypeUsage
from model.register.types import ElementRef
from view.schema_pane import SchemaPane
from view.schema.canvas import SchemaToolMode
from view.schema.cardinality_display import label_to_cardinality
from controller.commands import (
    CreateTypeCommand, DeleteTypeCommand, EditTypeCommand,
    AddFieldCommand, DeleteFieldCommand, EditFieldCommand, ReorderFieldCommand,
    AddTypeUsageCommand, RemoveTypeUsageCommand,
    CreateLinkCommand, DeleteLinkCommand, EditLinkCommand, SetLinkRoutingCommand,
    MoveElementCommand,
)


class SchemaEditorController(QObject):

    def __init__(self, model: SchemaEditorModel, pane: SchemaPane, space_id: str,
                 undo: QUndoStack, parent=None):
        super().__init__(parent)
        self._model    = model
        self._pane     = pane
        self._space_id = space_id
        self._undo     = undo
        self._model_connections: list = []

        self._wire_model()
        self._wire_view()
        self._populate_from_model()

    def teardown(self) -> None:
        """Disconnects this controller from the model so a closed tab's
        controller never reacts to further model signals."""
        for signal, slot in self._model_connections:
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self._model_connections.clear()

    # ── Signal wiring ─────────────────────────────────────────────────

    def _wire_model(self) -> None:
        m = self._model
        connections = [
            (m.type_changed,     self._on_type_changed),
            (m.usage_added,      self._on_usage_added),
            (m.usage_removed,    self._on_usage_removed),
            (m.link_added,       self._on_link_added),
            (m.link_removed,     self._on_link_removed),
            (m.link_changed,     self._on_link_changed),
            (m.position_changed, self._on_position_changed),
        ]
        for signal, slot in connections:
            signal.connect(slot)
        self._model_connections = connections

    def _wire_view(self) -> None:
        c = self._pane.canvas
        p = self._pane.properties

        # Canvas → controller
        c.add_type_requested.connect(self._req_add_type)
        c.add_link_requested.connect(self._req_add_link)
        c.position_changed.connect(self._req_move_type)
        c.type_selected.connect(self._on_canvas_type_selected)
        c.link_selected.connect(self._on_canvas_link_selected)
        c.selection_cleared.connect(p.show_nothing)
        c.delete_requested.connect(self._req_delete)
        c.type_double_clicked.connect(self._on_canvas_type_selected)
        c.link_routing_changed.connect(self._req_change_routing)
        c.field_reordered.connect(self._req_reorder_field)

        # Properties → controller
        p.type_name_changed.connect(self._req_rename_type)
        p.type_description_changed.connect(self._req_describe_type)
        p.field_added.connect(self._req_add_field)
        p.field_removed.connect(self._req_remove_field)
        p.field_changed.connect(self._req_change_field)
        p.link_name_changed.connect(self._req_rename_link)
        p.link_description_changed.connect(self._req_describe_link)
        p.link_cardinality_changed.connect(self._req_change_cardinality)
        p.link_routing_changed.connect(self._req_change_routing)

    def _populate_from_model(self) -> None:
        """A newly (re)opened tab's controller is constructed long after
        usage_added/link_added originally fired for pre-existing content —
        walk the model's current state through the same handlers once."""
        for usage in self._model.get_usages_for_space(self._space_id):
            self._on_usage_added(usage.id)
        for link in self._model.get_links_for_space(self._space_id):
            self._on_link_added(link.id)

    # ── Model → View handlers (filtered to this controller's Space) ────

    def _on_type_changed(self, type_id: str) -> None:
        t = self._model.get_type(type_id)
        if not t:
            return
        for usage in self._model.get_usages_for_type(type_id):
            if usage.space.id == self._space_id:
                self._pane.canvas.update_type_item(usage.id, t)

    def _on_usage_added(self, usage_id: str) -> None:
        usage = self._model.get_type_usage(usage_id)
        if not usage or usage.space.id != self._space_id:
            return
        t = self._model.get_type(usage.type.id)
        if not t:
            return
        pos = self._model.get_position(usage_id)
        self._pane.canvas.add_type_item(usage_id, t, pos)
        self._update_counts()
        self._pane.set_status(f"Type '{t.name}' added.")

    def _on_usage_removed(self, usage_id: str) -> None:
        if not self._pane.canvas.has_type_item(usage_id):
            return
        self._pane.canvas.remove_type_item(usage_id)
        self._update_counts()

    def _on_link_added(self, link_id: str) -> None:
        link = self._model.get_link(link_id)
        if not link or self._pane.canvas.has_link_item(link.id):
            return
        src = self._model.get_type_usage(link.source.id)
        if not src or src.space.id != self._space_id:
            return
        routing = self._model.get_link_routing(link_id)
        self._pane.canvas.add_link_item(link, routing)
        self._update_counts()
        self._pane.set_status(f"Link '{link.name}' added.")

    def _on_link_removed(self, link_id: str) -> None:
        if not self._pane.canvas.has_link_item(link_id):
            return
        self._pane.canvas.remove_link_item(link_id)
        self._update_counts()

    def _on_link_changed(self, link_id: str) -> None:
        if not self._pane.canvas.has_link_item(link_id):
            return
        link = self._model.get_link(link_id)
        if link:
            routing = self._model.get_link_routing(link_id)
            self._pane.canvas.update_link_item(link, routing)

    def _on_position_changed(self, element_id: str) -> None:
        if not self._pane.canvas.has_type_item(element_id):
            return
        pos = self._model.get_position(element_id)
        self._pane.canvas.update_type_position(element_id, pos.x, pos.y)

    # ── Canvas / Properties → Model handlers ─────────────────────────

    def _req_add_type(self, x: float, y: float) -> None:
        space = self._model.get_space(self._space_id)
        if not space:
            return
        type_def = TypeDefinition(name="NewType", description="")
        usage    = TypeUsage(space=ElementRef(space.id, space.name),
                             type=ElementRef(type_def.id, type_def.name))
        self._undo.beginMacro(f"Add Type '{type_def.name}'")
        self._undo.push(CreateTypeCommand(self._model, type_def))
        self._undo.push(AddTypeUsageCommand(self._model, usage, Point(x, y)))
        self._undo.endMacro()
        # Auto-switch back to Select tool after placing
        self._pane.activate_tool(SchemaToolMode.SELECT)

    def _req_add_link(self, src_usage_id: str, tgt_usage_id: str) -> None:
        if not self.is_link_permitted(src_usage_id, tgt_usage_id):
            self._pane.set_status("Link rejected: endpoints must be distinct "
                                  "types already placed in this Space.")
            return
        src_usage = self._model.get_type_usage(src_usage_id)
        tgt_usage = self._model.get_type_usage(tgt_usage_id)
        src_type  = self._model.get_type(src_usage.type.id)
        tgt_type  = self._model.get_type(tgt_usage.type.id)
        link = Link(
            name=f"{src_type.name}_to_{tgt_type.name}",
            source=ElementRef(id=src_usage_id, name=src_type.name),
            target=ElementRef(id=tgt_usage_id, name=tgt_type.name),
            cross_space=(src_usage.space.id != tgt_usage.space.id),
        )
        self._undo.push(CreateLinkCommand(self._model, link))

    def is_link_permitted(self, source_usage_id: str, target_usage_id: str) -> bool:
        """R-03.6: prevented at input time, not only at C-04 validation.
        Full C-04 validation still runs before every save regardless. Both
        endpoints must sit in this controller's own Space — cross-Space
        links aren't drawable from within a single Space's canvas (R-03.14
        leaves cross-Space relationship changes to C-03.1)."""
        if source_usage_id == target_usage_id:
            return False
        src = self._model.get_type_usage(source_usage_id)
        tgt = self._model.get_type_usage(target_usage_id)
        if not src or not tgt:
            return False
        if src.space.id != self._space_id or tgt.space.id != self._space_id:
            return False
        for l in self._model.get_links_for_usage(source_usage_id):
            if {l.source.id, l.target.id} == {source_usage_id, target_usage_id}:
                return False   # exact duplicate
        return True

    def _req_move_type(self, usage_id: str, x: float, y: float) -> None:
        old = self._model.get_position(usage_id)
        if (old.x, old.y) != (x, y):
            self._undo.push(MoveElementCommand(self._model, usage_id, (old.x, old.y), (x, y)))

    def _req_rename_type(self, type_id: str, name: str) -> None:
        t = self._model.get_type(type_id)
        if t and t.name != name:
            self._undo.push(EditTypeCommand(self._model, type_id, name, t.description))

    def _req_describe_type(self, type_id: str, description: str) -> None:
        t = self._model.get_type(type_id)
        if t and t.description != description:
            self._undo.push(EditTypeCommand(self._model, type_id, t.name, description))

    def _req_delete(self) -> None:
        usage_ids = self._pane.canvas.get_selected_type_usage_ids()
        link_ids  = self._pane.canvas.get_selected_link_ids()
        if not usage_ids and not link_ids:
            return

        to_delete_links = set(link_ids)
        for uid in usage_ids:
            for l in self._model.get_links_for_usage(uid):
                to_delete_links.add(l.id)

        self._undo.beginMacro("Delete Selection")
        for lid in to_delete_links:
            self._undo.push(DeleteLinkCommand(self._model, lid))
        for uid in usage_ids:
            usage = self._model.get_type_usage(uid)
            self._undo.push(RemoveTypeUsageCommand(self._model, uid))
            if usage:
                # No sharing of a Type across Spaces in this editor, so
                # removing its only usage tears the Type itself down too.
                self._undo.push(DeleteTypeCommand(self._model, usage.type.id))
        self._undo.endMacro()
        self._pane.properties.show_nothing()

    def _req_add_field(self, type_id: str) -> None:
        t = self._model.get_type(type_id)
        if not t:
            return
        first = not t.fields
        new_field = Field(
            name      = "id" if first else f"field{len(t.fields) + 1}",
            data_type = DataType.INTEGER if first else DataType.TEXT,
            required  = first,
        )
        self._undo.push(AddFieldCommand(self._model, type_id, new_field))
        updated = self._model.get_type(type_id)
        if updated:
            self._pane.properties.show_type(updated)

    def _req_reorder_field(self, type_id: str, from_idx: int, to_idx: int) -> None:
        t = self._model.get_type(type_id)
        if not t:
            return
        self._undo.push(ReorderFieldCommand(self._model, type_id, from_idx, to_idx))
        updated = self._model.get_type(type_id)
        if updated:
            self._pane.properties.show_type(updated)

    def _req_remove_field(self, type_id: str, field_id: str) -> None:
        self._undo.push(DeleteFieldCommand(self._model, type_id, field_id))
        updated = self._model.get_type(type_id)
        if updated:
            self._pane.properties.show_type(updated)

    def _req_change_field(self, type_id: str, field_id: str, name: str,
                          description: str, data_type_str: str, required: bool) -> None:
        t = self._model.get_type(type_id)
        if not t:
            return
        old = next((f for f in t.fields if f.id == field_id), None)
        if old is None:
            return
        data_type = DataType(data_type_str)
        changed = (old.name != name or old.description != description
                   or old.data_type != data_type or old.required != required)
        if changed:
            self._undo.push(EditFieldCommand(
                self._model, type_id, field_id, name, description,
                data_type, required, old.constraints))

    def _req_rename_link(self, link_id: str, name: str) -> None:
        l = self._model.get_link(link_id)
        if l and l.name != name:
            self._undo.push(EditLinkCommand(
                self._model, link_id, name, l.description,
                l.source_cardinality, l.cardinality))

    def _req_describe_link(self, link_id: str, description: str) -> None:
        l = self._model.get_link(link_id)
        if l and l.description != description:
            self._undo.push(EditLinkCommand(
                self._model, link_id, l.name, description,
                l.source_cardinality, l.cardinality))

    def _req_change_cardinality(self, link_id: str, src_label: str, tgt_label: str) -> None:
        l = self._model.get_link(link_id)
        if not l:
            return
        src_c = label_to_cardinality(src_label)
        tgt_c = label_to_cardinality(tgt_label)
        if ((src_c.min, src_c.max) != (l.source_cardinality.min, l.source_cardinality.max)
                or (tgt_c.min, tgt_c.max) != (l.cardinality.min, l.cardinality.max)):
            self._undo.push(EditLinkCommand(
                self._model, link_id, l.name, l.description, src_c, tgt_c))

    def _req_change_routing(self, link_id: str, routing: str) -> None:
        if self._model.get_link_routing(link_id) != routing:
            self._undo.push(SetLinkRoutingCommand(self._model, link_id, routing))

    def _on_canvas_type_selected(self, usage_id: str) -> None:
        usage = self._model.get_type_usage(usage_id)
        if not usage:
            return
        t = self._model.get_type(usage.type.id)
        if t:
            self._pane.properties.show_type(t)

    def _on_canvas_link_selected(self, link_id: str) -> None:
        l = self._model.get_link(link_id)
        if l:
            self._pane.properties.show_link(l)
            self._pane.properties.set_link_routing(self._model.get_link_routing(link_id))

    # ── Misc helpers ──────────────────────────────────────────────────

    def _update_counts(self) -> None:
        self._pane.update_counts(
            len(self._model.get_usages_for_space(self._space_id)),
            len(self._model.get_links_for_space(self._space_id)),
        )

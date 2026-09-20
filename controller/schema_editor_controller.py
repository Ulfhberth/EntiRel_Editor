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
  • is_link_permitted() / is_type_placeable() — the local pre-checks
    required by R-03.6 and §8: both Link endpoints in this Space (LR-1),
    at most one TypeUsage per Type per Space (DM-8), and no Link that
    repeats another one's pair *and* Verlinkungsart *and* name *and*
    cardinalities (LR-2). Several Links per pair and self links (LR-4)
    are explicitly allowed.

File I/O and PNG export are owned by main.py/AppController, not this
controller — see SaveLoadManager for the C-04-gated save/load flow.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject
from PyQt6.QtGui  import QUndoStack

from model.schema.schema_editor_model import SchemaEditorModel
from model.schema.elements  import (DataType, DEFAULT_LINK_TYPE, Field, Link,
                                     Point, TypeDefinition, TypeUsage)
from model.register.types import ElementRef
from view.schema_pane import SchemaPane
from view.schema.canvas import SchemaToolMode
from view.schema.cardinality_display import (label_to_cardinality,
                                              cardinality_to_label)
from view.schema.dialogs import LinkDialog, TypeChoice, TypeUsageDialog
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
        p.link_type_changed.connect(self._req_change_link_type)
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
        self._pane.set_status(f"TypeUsage of '{t.name}' added.")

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
        suffix = " (self link)" if link.source.id == link.target.id else ""
        self._pane.set_status(
            f"Link '{link.name}' «{link.link_type}» added{suffix}.")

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
        """RS-1: placing a Type means instantiating an *existing* Type of
        the Type-Register into this Space, or defining a new one — Types
        and TypeUsages are separate since M-9. Either way the result is a
        single undo step."""
        space = self._model.get_space(self._space_id)
        if not space:
            return

        dialog = TypeUsageDialog(self._type_choices(), space.name, self._pane)
        dialog.delete_type_requested.connect(
            lambda type_id, d=dialog: self._req_delete_type(type_id, d))
        accepted = dialog.exec()
        self._pane.activate_tool(SchemaToolMode.SELECT)
        if not accepted:
            return

        choice = dialog.result_choice()
        if not choice:
            return
        kind, value = choice

        if kind == "existing":
            type_def = self._model.get_type(value)
            if not type_def or not self.is_type_placeable(value):
                self._pane.set_status(
                    "Type rejected: it already has a TypeUsage in this Space (DM-8).")
                return
            usage = TypeUsage(space=ElementRef(space.id, space.name),
                              type=ElementRef(type_def.id, type_def.name))
            self._undo.push(AddTypeUsageCommand(self._model, usage, Point(x, y)))
            self._pane.set_status(
                f"Type '{type_def.name}' placed in Space '{space.name}'.")
            return

        type_def = TypeDefinition(name=value, description="")
        usage    = TypeUsage(space=ElementRef(space.id, space.name),
                             type=ElementRef(type_def.id, type_def.name))
        self._undo.beginMacro(f"Add Type '{type_def.name}'")
        self._undo.push(CreateTypeCommand(self._model, type_def))
        self._undo.push(AddTypeUsageCommand(self._model, usage, Point(x, y)))
        self._undo.endMacro()

    def _type_choices(self) -> list:
        """The Type-Register as the RS-1 dialog needs it — plain view data,
        assembled here so the dialog never reaches into the model."""
        return [
            TypeChoice(
                type_id     = t.id,
                name        = t.name,
                field_count = len(t.fields),
                usage_count = len(self._model.get_usages_for_type(t.id)),
                used_here   = self._model.get_usage_of_type_in_space(
                                  self._space_id, t.id) is not None,
            )
            for t in sorted(self._model.get_all_types(),
                            key=lambda t: t.name.lower())
        ]

    def _req_delete_type(self, type_id: str, dialog: TypeUsageDialog) -> None:
        """Explicit deletion of a Type from the Type-Register (M-9): only
        while no Space instantiates it, and undoable like anything else."""
        if self._model.is_type_used(type_id):
            return
        self._undo.push(DeleteTypeCommand(self._model, type_id))
        dialog.set_choices(self._type_choices())

    def is_type_placeable(self, type_id: str) -> bool:
        """DM-8: at most one TypeUsage per Type per Space."""
        return self._model.get_usage_of_type_in_space(self._space_id, type_id) is None

    def _req_add_link(self, src_usage_id: str, tgt_usage_id: str) -> None:
        """RS-5: after both endpoints have been clicked the editor asks for
        Verlinkungsart and both cardinalities (W-4) — the very traits that
        let several Links share one TypeUsage pair (LR-2). Source and
        target may be the same TypeUsage (self link, LR-4)."""
        if not self.is_link_permitted(src_usage_id, tgt_usage_id):
            self._pane.set_status("Link rejected: both endpoints must be "
                                  "TypeUsages of this Space (LR-1).")
            return
        src_usage = self._model.get_type_usage(src_usage_id)
        tgt_usage = self._model.get_type_usage(tgt_usage_id)
        src_type  = self._model.get_type(src_usage.type.id)
        tgt_type  = self._model.get_type(tgt_usage.type.id)
        if not src_type or not tgt_type:
            return

        default = Link()   # carries the RS-5 default cardinalities (1..1 / 0..N)
        dialog  = LinkDialog(
            source_name  = src_type.name,
            target_name  = tgt_type.name,
            name         = f"{src_type.name}_to_{tgt_type.name}",
            link_type    = DEFAULT_LINK_TYPE,
            source_label = cardinality_to_label(default.source_cardinality),
            target_label = cardinality_to_label(default.cardinality),
            existing_signatures = self._link_signatures(src_usage_id, tgt_usage_id),
            parent       = self._pane,
        )
        if not dialog.exec():
            return

        name, link_type, src_label, tgt_label = dialog.values()
        link = Link(
            name=name,
            link_type=link_type,
            source=ElementRef(id=src_usage_id, name=src_type.name),
            target=ElementRef(id=tgt_usage_id, name=tgt_type.name),
            source_cardinality=label_to_cardinality(src_label),
            cardinality=label_to_cardinality(tgt_label),
            cross_space=(src_usage.space.id != tgt_usage.space.id),
        )
        self._undo.push(CreateLinkCommand(self._model, link))

    def _link_signatures(self, source_usage_id: str, target_usage_id: str) -> set:
        """LR-2: what already distinguishes the Links between this pair.
        C-04 raises no finding for repeated pairs (§7.3), so a fully
        identical Link is refused at input time instead (§8)."""
        pair = {source_usage_id, target_usage_id}
        return {
            (l.link_type.strip().lower(), l.name.strip().lower(),
             cardinality_to_label(l.source_cardinality),
             cardinality_to_label(l.cardinality))
            for l in self._model.get_links_for_usage(source_usage_id)
            if {l.source.id, l.target.id} == pair
        }

    def is_link_permitted(self, source_usage_id: str, target_usage_id: str) -> bool:
        """R-03.6/§8: prevented at input time, not only at C-04 validation;
        the full C-04 run still happens before every save.

        LR-1: both endpoints must sit in this controller's own Space —
        cross-Space connections are SpaceRelations of the Kernstruktur
        (C-2/R-03.14), not Links. LR-2 and LR-4 mean neither a repeated
        TypeUsage pair nor a self link is rejected here; an exactly
        identical Link is caught by the creation dialog via
        _link_signatures()."""
        src = self._model.get_type_usage(source_usage_id)
        tgt = self._model.get_type_usage(target_usage_id)
        if not src or not tgt:
            return False
        return (src.space.id == self._space_id
                and tgt.space.id == self._space_id)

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
        """RS-7: `Entf` removes the selected TypeUsages together with the
        Links hanging off them, plus the selected Links, as one undo step.
        The underlying TypeDefinitions stay in the Type-Register (DM-5/M-9)
        and remain available to other Spaces — deleting a Type is a
        separate, explicit act in the RS-1 dialog."""
        usage_ids = self._pane.canvas.get_selected_type_usage_ids()
        link_ids  = self._pane.canvas.get_selected_link_ids()
        if not usage_ids and not link_ids:
            return

        to_delete_links = set(link_ids)
        for uid in usage_ids:
            for l in self._model.get_links_for_usage(uid):
                to_delete_links.add(l.id)

        # Noted before the deletion, so the status line can point out which
        # Types are now unused (C-04 will report them as REF-010 hints).
        affected_type_ids = {u.type.id for u in
                             (self._model.get_type_usage(uid) for uid in usage_ids)
                             if u is not None}

        self._undo.beginMacro("Delete Selection")
        for lid in to_delete_links:
            self._undo.push(DeleteLinkCommand(self._model, lid))
        for uid in usage_ids:
            self._undo.push(RemoveTypeUsageCommand(self._model, uid))
        self._undo.endMacro()
        self._pane.properties.show_nothing()

        if usage_ids:
            orphans = [t.name for t in
                       (self._model.get_type(tid) for tid in sorted(affected_type_ids))
                       if t is not None and not self._model.is_type_used(t.id)]
            if orphans:
                self._pane.set_status(
                    "TypeUsage(s) removed. Kept in the Type-Register, now "
                    "unused: " + ", ".join(orphans) + ".")
            else:
                self._pane.set_status(
                    "TypeUsage(s) removed. The Type(s) remain in the Type-Register.")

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
            self._show_type(updated)

    def _req_reorder_field(self, type_id: str, from_idx: int, to_idx: int) -> None:
        t = self._model.get_type(type_id)
        if not t:
            return
        self._undo.push(ReorderFieldCommand(self._model, type_id, from_idx, to_idx))
        updated = self._model.get_type(type_id)
        if updated:
            self._show_type(updated)

    def _req_remove_field(self, type_id: str, field_id: str) -> None:
        self._undo.push(DeleteFieldCommand(self._model, type_id, field_id))
        updated = self._model.get_type(type_id)
        if updated:
            self._show_type(updated)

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

    def _req_change_link_type(self, link_id: str, link_type: str) -> None:
        """RS-6: the Verlinkungsart is editable like any other Link trait.
        Its value set is open (LR-3/OP-A), so anything non-empty passes."""
        l = self._model.get_link(link_id)
        if l and link_type and l.link_type != link_type:
            self._undo.push(EditLinkCommand(
                self._model, link_id, l.name, l.description,
                l.source_cardinality, l.cardinality, link_type))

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
            self._show_type(t)

    def _show_type(self, type_def) -> None:
        """RS-2: editing a Type reaches every Space that instantiates it
        (M-9), so the panel is told how far the change carries."""
        spaces = {u.space.id for u in self._model.get_usages_for_type(type_def.id)}
        self._pane.properties.show_type(type_def, max(len(spaces), 1))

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

"""
TypeRegisterController — glue between SchemaEditorModel and the
TypeRegisterPane, i.e. the Type-Register (C-01.2) seen on its own.

One instance exists for the app's lifetime, like KernstrukturController:
the Type-Register tab is permanent and, unlike a Raumschema tab, needs no
Space to exist at all. That is the whole point — Rev. 2 treats a Type as
the space-independent Bauplan (§4.1/M-9) but offers no function to define
one outside a Space; this controller supplies it.

It reuses the very same commands the Raumschema tab uses (ADR-002), so a
Type created here, a field added there and a rename in either place all
land on the one shared QUndoStack and stay reversible together. Renaming
goes through EditTypeCommand, which keeps every ElementRef carrying that
name in sync within the same undo step (DM-3).
"""
from __future__ import annotations

from typing import List

from PyQt6.QtCore import QObject
from PyQt6.QtGui  import QUndoStack

from model.schema.schema_editor_model import SchemaEditorModel
from model.schema.elements import DataType, Field, TypeDefinition
from view.typeregister.pane import TypeRegisterPane, TypeRow
from controller.commands import (
    CreateTypeCommand, DeleteTypeCommand, EditTypeCommand,
    AddFieldCommand, DeleteFieldCommand, EditFieldCommand, ReorderFieldCommand,
)


class TypeRegisterController(QObject):

    def __init__(self, model: SchemaEditorModel, pane: TypeRegisterPane,
                 undo: QUndoStack, parent=None):
        super().__init__(parent)
        self._model = model
        self._pane  = pane
        self._undo  = undo

        self._wire_model()
        self._wire_view()
        self._refresh()

    # ── Signal wiring ─────────────────────────────────────────────────

    def _wire_model(self) -> None:
        m = self._model
        # Type events change the list itself; usage and space events change
        # only the "instantiated in …" column, but both are cheap refreshes.
        for signal in (m.type_added, m.type_removed, m.type_changed,
                       m.usage_added, m.usage_removed, m.usage_changed,
                       m.space_changed, m.space_removed):
            signal.connect(self._on_model_changed)
        m.model_cleared.connect(self._on_model_cleared)

    def _wire_view(self) -> None:
        p = self._pane
        p.type_create_requested.connect(self._req_create_type)
        p.type_selected.connect(self._on_type_selected)
        p.type_delete_requested.connect(self._req_delete_type)
        p.type_name_changed.connect(self._req_rename_type)
        p.type_description_changed.connect(self._req_describe_type)
        p.field_added.connect(self._req_add_field)
        p.field_removed.connect(self._req_remove_field)
        p.field_changed.connect(self._req_change_field)
        p.field_moved.connect(self._req_move_field)
        p.delete_requested.connect(self._req_delete_selected)

    # ── Model → View ──────────────────────────────────────────────────

    def _on_model_changed(self, *_args) -> None:
        self._refresh()

    def _on_model_cleared(self) -> None:
        self._pane.show_nothing()
        self._refresh()

    def _refresh(self) -> None:
        """Rebuild the list and re-show the selected Type. set_types()
        restores the previous selection itself, so this is safe to call
        after any model event."""
        self._pane.set_types(self._rows())
        type_id = self._pane.selected_type_id()
        if type_id:
            self._on_type_selected(type_id)
        else:
            self._pane.show_nothing()

    def _rows(self) -> List[TypeRow]:
        return [
            TypeRow(type_id=t.id, name=t.name, field_count=len(t.fields),
                    space_names=self._space_names_of(t.id))
            for t in sorted(self._model.get_all_types(), key=lambda t: t.name.lower())
        ]

    def _space_names_of(self, type_id: str) -> List[str]:
        """DM-2: the Type-Register knows nothing about Spaces — the mapping
        exists only through TypeUsages in the Schema-Register."""
        names, seen = [], set()
        for u in self._model.get_usages_for_type(type_id):
            if u.space.id in seen:
                continue
            seen.add(u.space.id)
            space = self._model.get_space(u.space.id)
            names.append(space.name if space else u.space.name)
        return sorted(names, key=str.lower)

    def _on_type_selected(self, type_id: str) -> None:
        t = self._model.get_type(type_id)
        if t:
            self._pane.show_type(t, self._space_names_of(type_id))
        else:
            self._pane.show_nothing()

    # ── View → Model ──────────────────────────────────────────────────

    def _req_create_type(self) -> None:
        """A Type defined here belongs to no Space (DM-2) — it becomes
        visible on a diagram only once RS-1 instantiates it."""
        type_def = TypeDefinition(name=self._unique_name("NewType"), description="")
        self._undo.push(CreateTypeCommand(self._model, type_def))
        self._pane.select_type(type_def.id)
        self._pane.set_status(
            f"Type '{type_def.name}' defined in the Type-Register. "
            "Place it into a Space with 'Add Type' in that Space's tab.")

    def _unique_name(self, base: str) -> str:
        """Not a schema rule — C-04 only forbids duplicate Type names within
        one Space (IDT-002), and the same name in different Spaces is legal.
        This just avoids handing the user three Types all called 'NewType'."""
        taken = {t.name.strip().lower() for t in self._model.get_all_types()}
        if base.lower() not in taken:
            return base
        i = 2
        while f"{base}{i}".lower() in taken:
            i += 1
        return f"{base}{i}"

    def _req_delete_selected(self) -> None:
        type_id = self._pane.selected_type_id()
        if type_id:
            self._req_delete_type(type_id)

    def _req_delete_type(self, type_id: str) -> None:
        """M-9: a Type is only ever deleted explicitly, and only while no
        Space instantiates it — otherwise REF-001 would break the pair."""
        t = self._model.get_type(type_id)
        if not t:
            return
        spaces = self._space_names_of(type_id)
        if spaces:
            self._pane.set_status(
                f"'{t.name}' cannot be deleted: still instantiated in "
                + ", ".join(spaces)
                + ". Remove those TypeUsages first (M-9).")
            return
        self._undo.push(DeleteTypeCommand(self._model, type_id))
        self._pane.set_status(f"Type '{t.name}' deleted from the Type-Register.")

    def _req_rename_type(self, type_id: str, name: str) -> None:
        t = self._model.get_type(type_id)
        if t and t.name != name:
            # DM-3: every copy of the name is carried along in this one step.
            self._undo.push(EditTypeCommand(self._model, type_id, name, t.description))

    def _req_describe_type(self, type_id: str, description: str) -> None:
        t = self._model.get_type(type_id)
        if t and t.description != description:
            self._undo.push(EditTypeCommand(self._model, type_id, t.name, description))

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

    def _req_remove_field(self, type_id: str, field_id: str) -> None:
        self._undo.push(DeleteFieldCommand(self._model, type_id, field_id))

    def _req_change_field(self, type_id: str, field_id: str, name: str,
                          description: str, data_type_str: str,
                          required: bool) -> None:
        t = self._model.get_type(type_id)
        if not t:
            return
        old = next((f for f in t.fields if f.id == field_id), None)
        if old is None:
            return
        data_type = DataType(data_type_str)
        if (old.name != name or old.description != description
                or old.data_type != data_type or old.required != required):
            self._undo.push(EditFieldCommand(
                self._model, type_id, field_id, name, description,
                data_type, required, old.constraints))

    def _req_move_field(self, type_id: str, from_idx: int, to_idx: int) -> None:
        if from_idx != to_idx:
            self._undo.push(ReorderFieldCommand(self._model, type_id,
                                                from_idx, to_idx))

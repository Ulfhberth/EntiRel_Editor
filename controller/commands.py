"""
Undo/redo command objects (Command pattern via QUndoCommand).
Each command knows how to redo *and* undo a single logical user action.

The Type/Field/TypeUsage/Link commands below are the QUndoCommand mapping
of the Raumschema-Editor's (C-03.2) `SchemaCommand` union from the
Schnittstellenbeschreibung; the controller composes several of them into
one undo step with QUndoStack macros for compound user gestures (e.g.
"draw a new Type" = CreateTypeCommand + AddTypeUsageCommand).
"""
from __future__ import annotations

from copy import deepcopy
from typing import List, Optional

from PyQt6.QtGui import QUndoCommand

from model.schema.elements          import Field, Link, Point, Space, SpaceRelation, TypeDefinition, TypeUsage
from model.schema.schema_editor_model import SchemaEditorModel
from model.register.types           import ElementRef


# ──────────────────────────────────────────────────────────────────────
# Type commands (C-01.2)
# ──────────────────────────────────────────────────────────────────────

class CreateTypeCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, type_def: TypeDefinition):
        super().__init__(f"Create Type '{type_def.name}'")
        self._model = model
        self._type  = deepcopy(type_def)

    def redo(self):
        self._model.add_type(deepcopy(self._type))

    def undo(self):
        self._model.remove_type(self._type.id)


class DeleteTypeCommand(QUndoCommand):
    """Removes a TypeDefinition from the Type-Register (C-01.2). Never a
    side effect of removing a TypeUsage (M-9) — the controller only pushes
    this for a Type no Space instantiates any more."""

    def __init__(self, model: SchemaEditorModel, type_id: str):
        t = model.get_type(type_id)
        super().__init__(f"Delete Type '{t.name if t else type_id}'")
        self._model = model
        self._type  = deepcopy(t)

    def redo(self):
        if self._type:
            self._model.remove_type(self._type.id)

    def undo(self):
        if self._type:
            self._model.add_type(deepcopy(self._type))


class EditTypeCommand(QUndoCommand):
    """Renaming a Type keeps every ElementRef that names it (TypeUsage.type,
    Link.source/target) in sync, so C-04's RED-001 check never fires from
    normal editor use (D12)."""

    def __init__(self, model: SchemaEditorModel, type_id: str,
                 new_name: str, new_description: str):
        t = model.get_type(type_id)
        super().__init__(f"Edit Type '{new_name}'")
        self._model           = model
        self._type_id         = type_id
        self._old_name        = t.name if t else new_name
        self._old_description = t.description if t else ""
        self._new_name        = new_name
        self._new_description = new_description

        self._old_usages: List[TypeUsage] = []
        self._old_links:  List[Link]      = []
        if t and t.name != new_name:
            usage_ids = set()
            for u in model.get_usages_for_type(type_id):
                self._old_usages.append(deepcopy(u))
                usage_ids.add(u.id)
            seen_links = set()
            for uid in usage_ids:
                for l in model.get_links_for_usage(uid):
                    if l.id not in seen_links:
                        self._old_links.append(deepcopy(l))
                        seen_links.add(l.id)

    def redo(self):
        t = self._model.get_type(self._type_id)
        if not t:
            return
        t.name, t.description = self._new_name, self._new_description
        self._model.update_type(t)

        usage_ids = {u.id for u in self._old_usages}
        for old_u in self._old_usages:
            u = self._model.get_type_usage(old_u.id)
            if u:
                u.type = ElementRef(id=self._type_id, name=self._new_name)
                self._model.update_type_usage(u)
        for old_l in self._old_links:
            l = self._model.get_link(old_l.id)
            if not l:
                continue
            if l.source.id in usage_ids:
                l.source = ElementRef(id=l.source.id, name=self._new_name)
            if l.target.id in usage_ids:
                l.target = ElementRef(id=l.target.id, name=self._new_name)
            self._model.update_link(l)

    def undo(self):
        t = self._model.get_type(self._type_id)
        if not t:
            return
        t.name, t.description = self._old_name, self._old_description
        self._model.update_type(t)
        for old_u in self._old_usages:
            self._model.update_type_usage(deepcopy(old_u))
        for old_l in self._old_links:
            self._model.update_link(deepcopy(old_l))


class SetTypeSidecarCommand(QUndoCommand):
    """Marks a Type as (or no longer as) the Sidecar of a non-Markdown
    element. Touches no name, so unlike EditTypeCommand there is no
    ElementRef cascade."""

    def __init__(self, model: SchemaEditorModel, type_id: str, sidecar: bool):
        t = model.get_type(type_id)
        name = t.name if t else type_id
        super().__init__(f"Mark Type '{name}' as Sidecar" if sidecar
                         else f"Unmark Type '{name}' as Sidecar")
        self._model    = model
        self._type_id  = type_id
        self._old      = t.sidecar if t else False
        self._new      = sidecar

    def _apply(self, value: bool) -> None:
        t = self._model.get_type(self._type_id)
        if t:
            t.sidecar = value
            self._model.update_type(t)

    def redo(self):
        self._apply(self._new)

    def undo(self):
        self._apply(self._old)


# ──────────────────────────────────────────────────────────────────────
# Field commands (C-01.2)
# ──────────────────────────────────────────────────────────────────────

class AddFieldCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, type_id: str, new_field: Field):
        super().__init__(f"Add Field '{new_field.name}'")
        self._model   = model
        self._type_id = type_id
        self._field   = deepcopy(new_field)

    def redo(self):
        t = self._model.get_type(self._type_id)
        if t:
            t.fields.append(deepcopy(self._field))
            self._model.update_type(t)

    def undo(self):
        t = self._model.get_type(self._type_id)
        if t:
            t.fields = [f for f in t.fields if f.id != self._field.id]
            self._model.update_type(t)


class DeleteFieldCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, type_id: str, field_id: str):
        t = model.get_type(type_id)
        f = next((x for x in t.fields if x.id == field_id), None) if t else None
        super().__init__(f"Delete Field '{f.name if f else field_id}'")
        self._model   = model
        self._type_id = type_id
        self._field   = deepcopy(f)
        self._index   = (t.fields.index(f) if t and f else -1)

    def redo(self):
        t = self._model.get_type(self._type_id)
        if t and self._field:
            t.fields = [x for x in t.fields if x.id != self._field.id]
            self._model.update_type(t)

    def undo(self):
        t = self._model.get_type(self._type_id)
        if t and self._field:
            idx = self._index if 0 <= self._index <= len(t.fields) else len(t.fields)
            t.fields.insert(idx, deepcopy(self._field))
            self._model.update_type(t)


class EditFieldCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, type_id: str, field_id: str,
                 name: str, description: str, data_type, required: bool,
                 constraints: list):
        super().__init__(f"Edit Field '{name}'")
        self._model    = model
        self._type_id  = type_id
        self._field_id = field_id

        t   = model.get_type(type_id)
        old = next((x for x in t.fields if x.id == field_id), None) if t else None
        self._old = deepcopy(old)
        self._new = deepcopy(old)
        if self._new:
            self._new.name, self._new.description = name, description
            self._new.data_type, self._new.required = data_type, required
            self._new.constraints = deepcopy(constraints)

    def redo(self):
        self._apply(self._new)

    def undo(self):
        self._apply(self._old)

    def _apply(self, field_value: Optional[Field]) -> None:
        if field_value is None:
            return
        t = self._model.get_type(self._type_id)
        if not t:
            return
        for i, f in enumerate(t.fields):
            if f.id == self._field_id:
                t.fields[i] = deepcopy(field_value)
                break
        self._model.update_type(t)


class ReorderFieldCommand(QUndoCommand):
    """Drag-reorder of fields within a Type box. Field order carries no
    schema semantics — this is a local editor convenience, not part of the
    spec's SchemaCommand union."""

    def __init__(self, model: SchemaEditorModel, type_id: str,
                 from_idx: int, to_idx: int):
        super().__init__("Reorder Field")
        self._model   = model
        self._type_id = type_id
        self._from    = from_idx
        self._to      = to_idx

    def redo(self):
        t = self._model.get_type(self._type_id)
        if t and 0 <= self._from < len(t.fields):
            f = t.fields.pop(self._from)
            t.fields.insert(self._to, f)
            self._model.update_type(t)

    def undo(self):
        t = self._model.get_type(self._type_id)
        if t and 0 <= self._to < len(t.fields):
            f = t.fields.pop(self._to)
            t.fields.insert(self._from, f)
            self._model.update_type(t)


# ──────────────────────────────────────────────────────────────────────
# TypeUsage commands (C-01.1)
# ──────────────────────────────────────────────────────────────────────

class AddTypeUsageCommand(QUndoCommand):
    """Places a Type in the current Space. Bundles the TypeUsage (C-01.1)
    with its initial Layout-Store position (C-02) since the two share the
    same creation/removal lifecycle in this single-space editor."""

    def __init__(self, model: SchemaEditorModel, usage: TypeUsage, position: Point):
        super().__init__("Place Type in Space")
        self._model    = model
        self._usage    = deepcopy(usage)
        self._position = Point(position.x, position.y)

    def redo(self):
        self._model.add_type_usage(deepcopy(self._usage))
        self._model.set_position(self._usage.id, self._position.x, self._position.y)

    def undo(self):
        self._model.remove_type_usage(self._usage.id)


class RemoveTypeUsageCommand(QUndoCommand):
    """DM-5/M-9: removes only the instantiation of a Type in this Space.
    The TypeDefinition stays in the Type-Register and remains available to
    other Spaces — deleting it is a separate, explicit act
    (DeleteTypeCommand, only while unused)."""

    def __init__(self, model: SchemaEditorModel, usage_id: str):
        super().__init__("Remove Type from Space")
        self._model    = model
        self._usage    = deepcopy(model.get_type_usage(usage_id))
        self._position = model.get_position(usage_id) if self._usage else None

    def redo(self):
        if self._usage:
            self._model.remove_type_usage(self._usage.id)

    def undo(self):
        if self._usage:
            self._model.add_type_usage(deepcopy(self._usage))
            if self._position:
                self._model.set_position(self._usage.id,
                                          self._position.x, self._position.y)


# ──────────────────────────────────────────────────────────────────────
# Link commands (C-01.1)
# ──────────────────────────────────────────────────────────────────────

class CreateLinkCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, link: Link):
        super().__init__(f"Create Link '{link.name}'")
        self._model = model
        self._link  = deepcopy(link)

    def redo(self):
        self._model.add_link(deepcopy(self._link))

    def undo(self):
        self._model.remove_link(self._link.id)


class DeleteLinkCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, link_id: str):
        l = model.get_link(link_id)
        super().__init__(f"Delete Link '{l.name if l else link_id}'")
        self._model = model
        self._link  = deepcopy(l)

    def redo(self):
        if self._link:
            self._model.remove_link(self._link.id)

    def undo(self):
        if self._link:
            self._model.add_link(deepcopy(self._link))


class EditLinkCommand(QUndoCommand):
    """Name, Verlinkungsart (LR-3), description and both cardinalities
    (W-4) in one step — these are exactly the traits several Links between
    one TypeUsage pair are told apart by (LR-2)."""

    def __init__(self, model: SchemaEditorModel, link_id: str,
                 name: str, description: str,
                 source_cardinality, cardinality,
                 link_type: Optional[str] = None):
        super().__init__(f"Edit Link '{name}'")
        self._model   = model
        self._link_id = link_id

        old = model.get_link(link_id)
        self._old = deepcopy(old)
        self._new = deepcopy(old)
        if self._new:
            self._new.name, self._new.description = name, description
            self._new.source_cardinality = deepcopy(source_cardinality)
            self._new.cardinality        = deepcopy(cardinality)
            if link_type is not None:
                self._new.link_type = link_type

    def redo(self):
        self._apply(self._new)

    def undo(self):
        self._apply(self._old)

    def _apply(self, value: Optional[Link]) -> None:
        if value:
            self._model.update_link(deepcopy(value))


class SetLinkRoutingCommand(QUndoCommand):
    """Routing mode lives in the Layout-Store (C-02: "Kantenführung"), not
    on the Link itself."""

    def __init__(self, model: SchemaEditorModel, link_id: str, routing: str):
        super().__init__("Change Link Routing")
        self._model   = model
        self._link_id = link_id
        self._old     = model.get_link_routing(link_id)
        self._new     = routing

    def redo(self):
        self._model.set_link_routing(self._link_id, self._new)

    def undo(self):
        self._model.set_link_routing(self._link_id, self._old)


# ──────────────────────────────────────────────────────────────────────
# Layout commands (C-02)
# ──────────────────────────────────────────────────────────────────────

class MoveElementCommand(QUndoCommand):
    """Writes only to the Layout-Store — a pure move never touches the
    schema (D3). Merges consecutive drags of the same element."""
    _CMD_ID = 1001

    def __init__(self, model: SchemaEditorModel, element_id: str,
                 old_pos: tuple[float, float], new_pos: tuple[float, float]):
        super().__init__("Move Element")
        self._model      = model
        self._element_id = element_id
        self._old_pos    = old_pos
        self._new_pos    = new_pos

    def id(self) -> int:          # required for mergeWith
        return self._CMD_ID

    def mergeWith(self, other: QUndoCommand) -> bool:
        if (isinstance(other, MoveElementCommand)
                and other._element_id == self._element_id):
            self._new_pos = other._new_pos
            return True
        return False

    def redo(self):
        self._model.set_position(self._element_id, *self._new_pos)

    def undo(self):
        self._model.set_position(self._element_id, *self._old_pos)


# ──────────────────────────────────────────────────────────────────────
# Space commands (C-01.1) — Kernstruktur-Editor (C-03.1)
# ──────────────────────────────────────────────────────────────────────

class CreateSpaceCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, space: Space, position: Point):
        super().__init__(f"Create Space '{space.name}'")
        self._model    = model
        self._space    = deepcopy(space)
        self._position = Point(position.x, position.y)

    def redo(self):
        self._model.add_space(deepcopy(self._space))
        self._model.set_position(self._space.id, self._position.x, self._position.y)

    def undo(self):
        self._model.remove_space(self._space.id)


class DeleteSpaceCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, space_id: str):
        s = model.get_space(space_id)
        super().__init__(f"Delete Space '{s.name if s else space_id}'")
        self._model    = model
        self._space    = deepcopy(s)
        self._position = model.get_position(space_id) if s else None

    def redo(self):
        if self._space:
            self._model.remove_space(self._space.id)

    def undo(self):
        if self._space:
            self._model.add_space(deepcopy(self._space))
            if self._position:
                self._model.set_position(self._space.id,
                                          self._position.x, self._position.y)


class EditSpaceCommand(QUndoCommand):
    """Renaming a Space keeps every ElementRef that names it (TypeUsage.space,
    SpaceRelation.source/target) in sync, mirroring EditTypeCommand's cascade."""

    def __init__(self, model: SchemaEditorModel, space_id: str,
                 new_name: str, new_description: str):
        s = model.get_space(space_id)
        super().__init__(f"Edit Space '{new_name}'")
        self._model           = model
        self._space_id        = space_id
        self._old_name        = s.name if s else new_name
        self._old_description = s.description if s else ""
        self._new_name        = new_name
        self._new_description = new_description

        self._old_usages    = []
        self._old_relations = []
        if s and s.name != new_name:
            self._old_usages = [deepcopy(u) for u in model.get_usages_for_space(space_id)]
            self._old_relations = [deepcopy(r) for r in model.get_relations_for_space(space_id)]

    def redo(self):
        s = self._model.get_space(self._space_id)
        if not s:
            return
        s.name, s.description = self._new_name, self._new_description
        self._model.update_space(s)

        for old_u in self._old_usages:
            u = self._model.get_type_usage(old_u.id)
            if u:
                u.space = ElementRef(id=self._space_id, name=self._new_name)
                self._model.update_type_usage(u)
        for old_r in self._old_relations:
            r = self._model.get_space_relation(old_r.id)
            if not r:
                continue
            if r.source.id == self._space_id:
                r.source = ElementRef(id=self._space_id, name=self._new_name)
            if r.target.id == self._space_id:
                r.target = ElementRef(id=self._space_id, name=self._new_name)
            self._model.update_space_relation(r)

    def undo(self):
        s = self._model.get_space(self._space_id)
        if not s:
            return
        s.name, s.description = self._old_name, self._old_description
        self._model.update_space(s)
        for old_u in self._old_usages:
            self._model.update_type_usage(deepcopy(old_u))
        for old_r in self._old_relations:
            self._model.update_space_relation(deepcopy(old_r))


# ──────────────────────────────────────────────────────────────────────
# SpaceRelation commands (C-01.1)
# ──────────────────────────────────────────────────────────────────────

class CreateSpaceRelationCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, relation: SpaceRelation):
        super().__init__(f"Create Space Relation '{relation.name}'")
        self._model    = model
        self._relation = deepcopy(relation)

    def redo(self):
        self._model.add_space_relation(deepcopy(self._relation))

    def undo(self):
        self._model.remove_space_relation(self._relation.id)


class DeleteSpaceRelationCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, relation_id: str):
        r = model.get_space_relation(relation_id)
        super().__init__(f"Delete Space Relation '{r.name if r else relation_id}'")
        self._model    = model
        self._relation = deepcopy(r)

    def redo(self):
        if self._relation:
            self._model.remove_space_relation(self._relation.id)

    def undo(self):
        if self._relation:
            self._model.add_space_relation(deepcopy(self._relation))


class EditSpaceRelationCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, relation_id: str,
                 name: str, description: str, direction: str):
        super().__init__(f"Edit Space Relation '{name}'")
        self._model       = model
        self._relation_id = relation_id
        old = model.get_space_relation(relation_id)
        self._old = deepcopy(old)
        self._new = deepcopy(old)
        if self._new:
            self._new.name, self._new.description = name, description
            self._new.direction = direction

    def redo(self):
        self._apply(self._new)

    def undo(self):
        self._apply(self._old)

    def _apply(self, value: Optional[SpaceRelation]) -> None:
        if value:
            self._model.update_space_relation(deepcopy(value))

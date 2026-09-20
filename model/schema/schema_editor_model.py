"""
SchemaEditorModel — the working, editable state of the Raumschema-Editor
(C-03.2): a TypeRegister (C-01.2), a SchemaRegister (C-01.1) and a
Layout-Store (C-02), held together and exposed as typed CRUD with Qt
signals. There is no separate semantic model (D2) — this *is* the register
content; commands mutate it directly and SaveLoadManager (de)serializes it.
"""
from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import QObject, pyqtSignal

from model.schema.elements import Link, Point, Space, SpaceRelation, TypeDefinition, TypeUsage
from model.register.layout_store import LayoutStore
from model.register.schema_register import SchemaRegister
from model.register.type_register import TypeRegister


class SchemaEditorModel(QObject):

    # Signals — emitted after the respective operation has completed.
    type_added         = pyqtSignal(str)   # type_id
    type_removed       = pyqtSignal(str)   # type_id
    type_changed       = pyqtSignal(str)   # type_id

    usage_added         = pyqtSignal(str)  # usage_id
    usage_removed       = pyqtSignal(str)  # usage_id
    usage_changed       = pyqtSignal(str)  # usage_id

    link_added          = pyqtSignal(str)  # link_id
    link_removed        = pyqtSignal(str)  # link_id
    link_changed        = pyqtSignal(str)  # link_id

    space_added          = pyqtSignal(str)
    space_removed        = pyqtSignal(str)
    space_changed        = pyqtSignal(str)

    space_relation_added   = pyqtSignal(str)
    space_relation_removed = pyqtSignal(str)
    space_relation_changed = pyqtSignal(str)

    position_changed     = pyqtSignal(str)  # element_id (usage id or link id)

    model_cleared         = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._types:  TypeRegister   = TypeRegister()
        self._schema: SchemaRegister = SchemaRegister()
        self._layout: LayoutStore    = LayoutStore()

    # ── Register access (for SaveLoadManager / validator) ───────────────

    @property
    def type_register(self) -> TypeRegister:
        return self._types

    @property
    def schema_register(self) -> SchemaRegister:
        return self._schema

    @property
    def layout_store(self) -> LayoutStore:
        return self._layout

    def load_registers(self, types: TypeRegister, schema: SchemaRegister,
                        layout: LayoutStore) -> None:
        """Replace the working state (used by SaveLoadManager after C-04 has
        already accepted the loaded registers). Rebuilds through the normal
        add_* API — not a silent bulk swap — so every view listening for
        type_added/usage_added/link_added repopulates itself exactly as it
        would from interactive editing; only model_cleared alone would leave
        the canvas empty."""
        loaded_types     = list(types.types)
        loaded_spaces    = list(schema.spaces)
        loaded_relations = list(schema.space_relations)
        loaded_usages    = list(schema.type_usages)
        loaded_links     = list(schema.links)

        self._types  = TypeRegister(format_version=types.format_version,
                                    content_hash=types.content_hash)
        self._types._doc = types._doc   # preserve ruamel doc for idempotent re-save
        self._schema = SchemaRegister(format_version=schema.format_version,
                                      content_hash=schema.content_hash)
        self._schema._doc = schema._doc
        self._layout = layout
        self.model_cleared.emit()

        for t in loaded_types:
            self.add_type(t)
        for s in loaded_spaces:
            self.add_space(s)
        for r in loaded_relations:
            self.add_space_relation(r)
        for u in loaded_usages:
            self.add_type_usage(u)
        for l in loaded_links:
            self.add_link(l)

    # ── Type (C-01.2) ────────────────────────────────────────────────

    def add_type(self, type_def: TypeDefinition) -> None:
        self._types.types.append(type_def)
        self.type_added.emit(type_def.id)

    def remove_type(self, type_id: str) -> Optional[TypeDefinition]:
        t = self.get_type(type_id)
        if t is not None:
            self._types.types.remove(t)
            self.type_removed.emit(type_id)
        return t

    def update_type(self, type_def: TypeDefinition) -> None:
        idx = next((i for i, t in enumerate(self._types.types) if t.id == type_def.id), None)
        if idx is not None:
            self._types.types[idx] = type_def
            self.type_changed.emit(type_def.id)

    def get_type(self, type_id: str) -> Optional[TypeDefinition]:
        return self._types.get_type(type_id)

    def get_all_types(self) -> List[TypeDefinition]:
        return list(self._types.types)

    # ── TypeUsage (C-01.1) ───────────────────────────────────────────

    def add_type_usage(self, usage: TypeUsage) -> None:
        self._schema.type_usages.append(usage)
        self.usage_added.emit(usage.id)

    def remove_type_usage(self, usage_id: str) -> Optional[TypeUsage]:
        u = self.get_type_usage(usage_id)
        if u is not None:
            self._schema.type_usages.remove(u)
            self._layout.remove(usage_id)
            self.usage_removed.emit(usage_id)
        return u

    def update_type_usage(self, usage: TypeUsage) -> None:
        idx = next((i for i, u in enumerate(self._schema.type_usages) if u.id == usage.id), None)
        if idx is not None:
            self._schema.type_usages[idx] = usage
            self.usage_changed.emit(usage.id)

    def get_type_usage(self, usage_id: str) -> Optional[TypeUsage]:
        return self._schema.get_type_usage(usage_id)

    def get_all_type_usages(self) -> List[TypeUsage]:
        return list(self._schema.type_usages)

    def get_usages_for_type(self, type_id: str) -> List[TypeUsage]:
        return [u for u in self._schema.type_usages if u.type.id == type_id]

    def get_usage_of_type_in_space(self, space_id: str, type_id: str) -> Optional[TypeUsage]:
        """DM-8: a Type has at most one TypeUsage per Space."""
        return self._schema.usage_of_type_in_space(space_id, type_id)

    def is_type_used(self, type_id: str) -> bool:
        """M-9: a Type outlives its TypeUsages, so deleting it from the
        Type-Register is only safe while nothing instantiates it."""
        return any(u.type.id == type_id for u in self._schema.type_usages)

    # ── Link (C-01.1) ────────────────────────────────────────────────

    def add_link(self, link: Link) -> None:
        self._schema.links.append(link)
        self.link_added.emit(link.id)

    def remove_link(self, link_id: str) -> Optional[Link]:
        l = self.get_link(link_id)
        if l is not None:
            self._schema.links.remove(l)
            self.link_removed.emit(link_id)
        return l

    def update_link(self, link: Link) -> None:
        idx = next((i for i, l in enumerate(self._schema.links) if l.id == link.id), None)
        if idx is not None:
            self._schema.links[idx] = link
            self.link_changed.emit(link.id)

    def get_link(self, link_id: str) -> Optional[Link]:
        return self._schema.get_link(link_id)

    def get_all_links(self) -> List[Link]:
        return list(self._schema.links)

    def get_links_for_usage(self, usage_id: str) -> List[Link]:
        return self._schema.links_for_usage(usage_id)

    # ── Space (C-01.1) ───────────────────────────────────────────────

    def add_space(self, space: Space) -> None:
        self._schema.spaces.append(space)
        self.space_added.emit(space.id)

    def remove_space(self, space_id: str) -> Optional[Space]:
        s = self.get_space(space_id)
        if s is not None:
            self._schema.spaces.remove(s)
            self._layout.remove(space_id)
            self.space_removed.emit(space_id)
        return s

    def update_space(self, space: Space) -> None:
        idx = next((i for i, s in enumerate(self._schema.spaces) if s.id == space.id), None)
        if idx is not None:
            self._schema.spaces[idx] = space
            self.space_changed.emit(space.id)

    def get_space(self, space_id: str) -> Optional[Space]:
        return self._schema.get_space(space_id)

    def get_all_spaces(self) -> List[Space]:
        return list(self._schema.spaces)

    def get_usages_for_space(self, space_id: str) -> List[TypeUsage]:
        return self._schema.usages_for_space(space_id)

    def get_links_for_space(self, space_id: str) -> List[Link]:
        seen: dict[str, Link] = {}
        for usage in self.get_usages_for_space(space_id):
            for link in self.get_links_for_usage(usage.id):
                seen[link.id] = link
        return list(seen.values())

    def can_delete_space(self, space_id: str) -> bool:
        """R-03.13: a Space with Types placed in it, or with a SpaceRelation
        to/from it, cannot be removed."""
        if self.get_usages_for_space(space_id):
            return False
        if any(r.source.id == space_id or r.target.id == space_id
               for r in self._schema.space_relations):
            return False
        return True

    # ── SpaceRelation (C-01.1) ───────────────────────────────────────

    def add_space_relation(self, relation: SpaceRelation) -> None:
        self._schema.space_relations.append(relation)
        self.space_relation_added.emit(relation.id)

    def remove_space_relation(self, relation_id: str) -> Optional[SpaceRelation]:
        r = self.get_space_relation(relation_id)
        if r is not None:
            self._schema.space_relations.remove(r)
            self.space_relation_removed.emit(relation_id)
        return r

    def update_space_relation(self, relation: SpaceRelation) -> None:
        idx = next((i for i, r in enumerate(self._schema.space_relations)
                    if r.id == relation.id), None)
        if idx is not None:
            self._schema.space_relations[idx] = relation
            self.space_relation_changed.emit(relation.id)

    def get_space_relation(self, relation_id: str) -> Optional[SpaceRelation]:
        return next((r for r in self._schema.space_relations if r.id == relation_id), None)

    def get_all_space_relations(self) -> List[SpaceRelation]:
        return list(self._schema.space_relations)

    def get_relations_for_space(self, space_id: str) -> List[SpaceRelation]:
        return [r for r in self._schema.space_relations
                if r.source.id == space_id or r.target.id == space_id]

    # ── Layout (C-02) ────────────────────────────────────────────────

    def get_position(self, element_id: str) -> Point:
        return self._layout.ensure_position(element_id)

    def set_position(self, element_id: str, x: float, y: float) -> None:
        self._layout.set_position(element_id, x, y)
        self.position_changed.emit(element_id)

    def remove_position(self, element_id: str) -> None:
        self._layout.remove(element_id)

    def get_link_routing(self, link_id: str) -> str:
        return self._layout.get_routing(link_id)

    def set_link_routing(self, link_id: str, routing: str) -> None:
        self._layout.set_routing(link_id, routing)
        self.link_changed.emit(link_id)   # routing is display state, but links redraw on it

    # ── Bulk ─────────────────────────────────────────────────────────

    def clear(self) -> None:
        self._types  = TypeRegister()
        self._schema = SchemaRegister()
        self._layout = LayoutStore()
        self.model_cleared.emit()

"""
ERDModel — the single source of truth for diagram state.
Emits Qt signals so controllers / views can react to changes.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Dict, List, Optional
from PyQt6.QtCore import QObject, pyqtSignal
from model.elements import Entity, Attribute, Relationship


class ERDModel(QObject):
    

    # Signals added Emitted after the respective operation has completed
    entity_added          = pyqtSignal(str)   # entity_id
    entity_removed        = pyqtSignal(str)   # entity_id
    entity_changed        = pyqtSignal(str)   # entity_id

    relationship_added    = pyqtSignal(str)   # relationship_id
    relationship_removed  = pyqtSignal(str)   # relationship_id
    relationship_changed  = pyqtSignal(str)   # relationship_id

    model_cleared         = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entities:      Dict[str, Entity]       = {}
        self._relationships: Dict[str, Relationship] = {}

    # ------------------------------------------------------------------
    # Entity operations
    # ------------------------------------------------------------------

    def add_entity(self, entity: Entity) -> None:
        self._entities[entity.id] = entity
        self.entity_added.emit(entity.id)

    def remove_entity(self, entity_id: str) -> Optional[Entity]:
        entity = self._entities.pop(entity_id, None)
        if entity is None:
            return None
        # Cascade: remove all relationships that reference this entity
        dangling = [
            r.id for r in self._relationships.values()
            if r.source_id == entity_id or r.target_id == entity_id
        ]
        for rid in dangling:
            self.remove_relationship(rid)
        self.entity_removed.emit(entity_id)
        return entity

    def update_entity(self, entity: Entity) -> None:
        if entity.id in self._entities:
            self._entities[entity.id] = entity
            self.entity_changed.emit(entity.id)

    def get_entity(self, entity_id: str) -> Optional[Entity]:
        return self._entities.get(entity_id)

    def get_all_entities(self) -> List[Entity]:
        return list(self._entities.values())

    # ------------------------------------------------------------------
    # Relationship operations
    # ------------------------------------------------------------------

    def add_relationship(self, relationship: Relationship) -> None:
        self._relationships[relationship.id] = relationship
        self.relationship_added.emit(relationship.id)

    def remove_relationship(self, relationship_id: str) -> Optional[Relationship]:
        rel = self._relationships.pop(relationship_id, None)
        if rel is not None:
            self.relationship_removed.emit(relationship_id)
        return rel

    def update_relationship(self, relationship: Relationship) -> None:
        if relationship.id in self._relationships:
            self._relationships[relationship.id] = relationship
            self.relationship_changed.emit(relationship.id)

    def get_relationship(self, relationship_id: str) -> Optional[Relationship]:
        return self._relationships.get(relationship_id)

    def get_all_relationships(self) -> List[Relationship]:
        return list(self._relationships.values())

    def get_relationships_for_entity(self, entity_id: str) -> List[Relationship]:
        return [
            r for r in self._relationships.values()
            if r.source_id == entity_id or r.target_id == entity_id
        ]

    # ------------------------------------------------------------------
    # Bulk operations
    # ------------------------------------------------------------------

    def clear(self) -> None:
        self._entities.clear()
        self._relationships.clear()
        self.model_cleared.emit()

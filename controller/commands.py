"""
Undo/redo command objects (Command pattern via QUndoCommand).
Each command knows how to redo *and* undo a single logical user action.
"""
from __future__ import annotations

from copy import deepcopy
from typing import List, Optional

from PyQt6.QtGui import QUndoCommand

from model.elements import Entity, Attribute, Relationship
from model.erd_model import ERDModel


# ──────────────────────────────────────────────────────────────────────
# Entity commands
# ──────────────────────────────────────────────────────────────────────

class AddEntityCommand(QUndoCommand):
    def __init__(self, model: ERDModel, entity: Entity):
        super().__init__(f"Add Entity '{entity.name}'")
        self._model  = model
        self._entity = deepcopy(entity)

    def redo(self):
        self._model.add_entity(deepcopy(self._entity))

    def undo(self):
        self._model.remove_entity(self._entity.id)


class RemoveEntityCommand(QUndoCommand):
    def __init__(self, model: ERDModel, entity_id: str):
        entity = model.get_entity(entity_id)
        super().__init__(f"Remove Entity '{entity.name if entity else entity_id}'")
        self._model         = model
        self._entity        = deepcopy(entity)
        self._relationships = deepcopy(model.get_relationships_for_entity(entity_id))

    def redo(self):
        if self._entity:
            self._model.remove_entity(self._entity.id)

    def undo(self):
        if self._entity:
            self._model.add_entity(deepcopy(self._entity))
            for rel in self._relationships:
                self._model.add_relationship(deepcopy(rel))


class MoveEntityCommand(QUndoCommand):
    """Merges consecutive moves of the same entity into one undo step."""
    _CMD_ID = 1001

    def __init__(self, model: ERDModel, entity_id: str,
                 old_pos: tuple[float, float], new_pos: tuple[float, float]):
        super().__init__("Move Entity")
        self._model     = model
        self._entity_id = entity_id
        self._old_pos   = old_pos
        self._new_pos   = new_pos

    def id(self) -> int:          # required for mergeWith
        return self._CMD_ID

    def mergeWith(self, other: QUndoCommand) -> bool:
        if (isinstance(other, MoveEntityCommand)
                and other._entity_id == self._entity_id):
            self._new_pos = other._new_pos
            return True
        return False

    def redo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity:
            entity.x, entity.y = self._new_pos
            self._model.update_entity(entity)

    def undo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity:
            entity.x, entity.y = self._old_pos
            self._model.update_entity(entity)


class RenameEntityCommand(QUndoCommand):
    def __init__(self, model: ERDModel, entity_id: str,
                 old_name: str, new_name: str):
        super().__init__(f"Rename Entity to '{new_name}'")
        self._model     = model
        self._entity_id = entity_id
        self._old_name  = old_name
        self._new_name  = new_name

    def redo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity:
            entity.name = self._new_name
            self._model.update_entity(entity)

    def undo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity:
            entity.name = self._old_name
            self._model.update_entity(entity)


# ──────────────────────────────────────────────────────────────────────
# Attribute commands
# ──────────────────────────────────────────────────────────────────────

class AddAttributeCommand(QUndoCommand):
    def __init__(self, model: ERDModel, entity_id: str, attribute: Attribute):
        super().__init__(f"Add Attribute '{attribute.name}'")
        self._model     = model
        self._entity_id = entity_id
        self._attribute = deepcopy(attribute)

    def redo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity:
            entity.attributes.append(deepcopy(self._attribute))
            self._model.update_entity(entity)

    def undo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity:
            entity.attributes = [a for a in entity.attributes
                                  if a.id != self._attribute.id]
            self._model.update_entity(entity)


class RemoveAttributeCommand(QUndoCommand):
    def __init__(self, model: ERDModel, entity_id: str, attribute_id: str):
        entity = model.get_entity(entity_id)
        attr   = next((a for a in entity.attributes
                        if a.id == attribute_id), None) if entity else None
        super().__init__(f"Remove Attribute '{attr.name if attr else attribute_id}'")
        self._model     = model
        self._entity_id = entity_id
        self._attribute = deepcopy(attr)
        self._index     = (entity.attributes.index(attr)
                           if entity and attr else -1)

    def redo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity and self._attribute:
            entity.attributes = [a for a in entity.attributes
                                  if a.id != self._attribute.id]
            self._model.update_entity(entity)

    def undo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity and self._attribute:
            if 0 <= self._index <= len(entity.attributes):
                entity.attributes.insert(self._index, deepcopy(self._attribute))
            else:
                entity.attributes.append(deepcopy(self._attribute))
            self._model.update_entity(entity)


class ReorderAttributeCommand(QUndoCommand):
    def __init__(self, model: ERDModel, entity_id: str,
                 from_idx: int, to_idx: int):
        super().__init__("Reorder Attribute")
        self._model     = model
        self._entity_id = entity_id
        self._from_idx  = from_idx
        self._to_idx    = to_idx

    def redo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity and 0 <= self._from_idx < len(entity.attributes):
            attr = entity.attributes.pop(self._from_idx)
            entity.attributes.insert(self._to_idx, attr)
            self._model.update_entity(entity)

    def undo(self):
        entity = self._model.get_entity(self._entity_id)
        if entity and 0 <= self._to_idx < len(entity.attributes):
            attr = entity.attributes.pop(self._to_idx)
            entity.attributes.insert(self._from_idx, attr)
            self._model.update_entity(entity)


# ──────────────────────────────────────────────────────────────────────
# Relationship commands
# ──────────────────────────────────────────────────────────────────────

class AddRelationshipCommand(QUndoCommand):
    def __init__(self, model: ERDModel, relationship: Relationship):
        super().__init__(f"Add Relationship '{relationship.name}'")
        self._model        = model
        self._relationship = deepcopy(relationship)

    def redo(self):
        self._model.add_relationship(deepcopy(self._relationship))

    def undo(self):
        self._model.remove_relationship(self._relationship.id)


class RemoveRelationshipCommand(QUndoCommand):
    def __init__(self, model: ERDModel, relationship_id: str):
        rel = model.get_relationship(relationship_id)
        super().__init__(f"Remove Relationship '{rel.name if rel else relationship_id}'")
        self._model        = model
        self._relationship = deepcopy(rel)

    def redo(self):
        if self._relationship:
            self._model.remove_relationship(self._relationship.id)

    def undo(self):
        if self._relationship:
            self._model.add_relationship(deepcopy(self._relationship))

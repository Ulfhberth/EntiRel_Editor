"""
Raumschema-Editor (C-03.2) domain aliases — pure re-exports of the register
dataclasses (model/register). Per D2 there is no separate semantic model:
the editable model IS the register content plus a Layout-Store, so this
module only gives the rest of the app (controller/view) one familiar import
point instead of duplicating types.
"""
from __future__ import annotations

from model.register.type_register import Field, TypeDefinition
from model.register.schema_register import Space, SpaceRelation, TypeUsage, Link
from model.register.types import (Cardinality, Constraint, DataType, ElementRef,
                                   DEFAULT_LINK_TYPE, LINK_TYPE_SUGGESTIONS)
from model.register.layout_store import Point

__all__ = [
    "Field", "TypeDefinition", "Space", "SpaceRelation", "TypeUsage", "Link",
    "Cardinality", "Constraint", "DataType", "ElementRef", "Point",
    "DEFAULT_LINK_TYPE", "LINK_TYPE_SUGGESTIONS",
]

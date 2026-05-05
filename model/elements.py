"""
Data model elements: Entity, Attribute, Relationship.
Pure Python dataclasses — no Qt dependency.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List
import uuid


class DataType(Enum):
    INTEGER   = "INTEGER"
    VARCHAR   = "VARCHAR"
    TEXT      = "TEXT"
    BOOLEAN   = "BOOLEAN"
    DATE      = "DATE"
    TIMESTAMP = "TIMESTAMP"
    FLOAT     = "FLOAT"
    DECIMAL   = "DECIMAL"


@dataclass
class Attribute:
    id:             str  = field(default_factory=lambda: str(uuid.uuid4()))
    name:           str  = "attribute"
    data_type:      str  = "VARCHAR"
    is_primary_key: bool = False
    is_foreign_key: bool = False
    is_nullable:    bool = True


@dataclass
class Entity:
    id:         str             = field(default_factory=lambda: str(uuid.uuid4()))
    name:       str             = "Entity"
    x:          float           = 100.0
    y:          float           = 100.0
    attributes: List[Attribute] = field(default_factory=list)


@dataclass
class Relationship:
    id:                   str = field(default_factory=lambda: str(uuid.uuid4()))
    name:                 str = "relates_to"
    source_id:            str = ""
    target_id:            str = ""
    source_cardinality:   str = "1"
    target_cardinality:   str = "N"
    routing:              str = "straight"   # "straight" | "angled"

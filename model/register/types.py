"""
Shared primitive and helper types used across the register (C-01), layout
store (C-02) and validator (C-04) — see the Schnittstellenbeschreibung's
"Notation und Basistypen" section. Pure dataclasses, no Qt dependency.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Union

FORMAT_VERSION = "1.0"

# Verlinkungsarten (LR-3). OP-A is still open — the relationship between
# this list and Schicht 0's global link vocabulary (S-9, Cap <= 8) has not
# been decided — so these are *suggestions* offered in the UI, not a closed
# value set: a Link.link_type may hold any non-empty string and C-04
# deliberately raises no finding for an unlisted one. Replace this tuple
# once OP-A is settled.
LINK_TYPE_SUGGESTIONS = (
    "references",
    "contains",
    "dependsOn",
    "describes",
    "derivedFrom",
    "partOf",
    "relatedTo",
    "succeeds",
)

DEFAULT_LINK_TYPE = LINK_TYPE_SUGGESTIONS[0]


class DataType(str, Enum):
    TEXT        = "text"
    INTEGER     = "integer"
    DECIMAL     = "decimal"
    BOOLEAN     = "boolean"
    DATE        = "date"
    TIMESTAMP   = "timestamp"
    ENUMERATION = "enumeration"
    REFERENCE   = "reference"


@dataclass
class ElementRef:
    """Verweis mit mitgeführtem Klarnamen nach R-01.5 und D12."""
    id:   str
    name: str


@dataclass
class Cardinality:
    min: int = 0
    max: Union[int, str] = "unbounded"   # int, or the literal "unbounded"


@dataclass
class Constraint:
    """Ausgezeichnete Union der vier Constraint-Arten; nur die zum `kind`
    passenden Felder sind belegt."""
    kind:          str                     # "range" | "pattern" | "enumeration" | "conditional"
    min:           Optional[float] = None
    max:           Optional[float] = None
    regex:         Optional[str]   = None
    values:        List[str]       = field(default_factory=list)
    when_field:    Optional[str]   = None
    when_value:    Optional[str]   = None
    then_required: Optional[bool]  = None


@dataclass
class SourceLocation:
    file:   str = ""
    line:   int = 0
    column: int = 0


def content_hash(text: str) -> str:
    """SHA-256 über die normalisierte Datei (64 Hexzeichen), R-01.x / ContentHash."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

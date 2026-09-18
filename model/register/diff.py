"""
C-05 Diff- und Migrationsanalyse — STUB.

The data shapes (`DiffRequest`/`DiffReport`/`Change`/…) match the
Schnittstellenbeschreibung exactly, and `controller/erd_controller.py` calls
`diff()` at the point the spec requires it ("Aufruf von C-05 bei kritischen
Änderungen", R-03.5). The actual change-classification algorithm — comparing
a base and a target RegisterPair element-by-element and classifying each
difference as additive/restricting/removing/restructuring — is real,
scoped work of its own and is deliberately left unimplemented here; this
stub always returns the conservative "nothing to confirm" result so the
call site exists and is exercised without blocking C-03.2 on it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from model.register.schema_register import SchemaRegister
from model.register.type_register import TypeRegister
from model.register.types import ElementRef

ChangeClass = str   # "additive" | "restricting" | "removing" | "restructuring"
ChangeKind  = str   # "added" | "removed" | "renamed" | "described" | "typeChanged"
                    # | "requiredChanged" | "constraintChanged" | "cardinalityChanged"
                    # | "targetChanged" | "spaceChanged"


@dataclass
class RegisterPair:
    schema: SchemaRegister
    types:  TypeRegister


@dataclass
class InventorySummary:
    record_counts: Dict[str, int] = field(default_factory=dict)


@dataclass
class Change:
    id:               str
    change_class:     ChangeClass
    kind:             ChangeKind
    artifact:         str                  # "schemaRegister" | "typeRegister"
    element:          ElementRef
    before:           Optional[object] = None
    after:            Optional[object] = None
    affected_usages:  List[ElementRef] = field(default_factory=list)
    affected_records: Optional[int]   = None
    rationale:        str             = ""


@dataclass
class DiffRequest:
    base:   RegisterPair    # produktiver Stand
    target: RegisterPair    # Arbeitsstand


@dataclass
class DiffReport:
    base_hashes:           Dict[str, str]
    target_hashes:         Dict[str, str]
    changes:               List[Change]  = field(default_factory=list)
    summary:                Dict[str, int] = field(default_factory=dict)
    highest_class:          ChangeClass    = "additive"
    migration_required:     bool           = False
    confirmation_required:  bool           = False


def diff(request: DiffRequest, inventory: Optional[InventorySummary] = None) -> DiffReport:
    return DiffReport(
        base_hashes={"schema": request.base.schema.content_hash,
                     "types": request.base.types.content_hash},
        target_hashes={"schema": request.target.schema.content_hash,
                       "types": request.target.types.content_hash},
        changes=[],
        summary={"additive": 0, "restricting": 0, "removing": 0, "restructuring": 0},
        highest_class="additive",
        migration_required=False,
        confirmation_required=False,
    )

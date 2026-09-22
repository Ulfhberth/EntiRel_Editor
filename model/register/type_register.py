"""
Type-Register (C-01.2) — maßgebliche Beschreibung der Typen mit Feldern,
Datentypen und Constraints. Enthält gemäß R-01.13 keine Angaben zu Räumen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from model.register import _yaml_io
from model.register.element_id import new_element_id
from model.register.types import Constraint, DataType, FORMAT_VERSION


@dataclass
class Field:
    id:          str            = field(default_factory=new_element_id)
    name:        str            = "field"
    description: str            = ""
    data_type:   DataType       = DataType.TEXT
    required:    bool           = False
    constraints: List[Constraint] = field(default_factory=list)


@dataclass
class TypeDefinition:
    """`sidecar` is a documented, additive extension beyond the spec's Type
    (id/name/description/fields only): it marks the Type as the Sidecar of an
    element that is not defined in Markdown itself — a companion carrying
    that element's metadata — so the Raumschema diagram can flag it."""
    id:          str          = field(default_factory=new_element_id)
    name:        str          = "Type"
    description: str          = ""
    fields:      List[Field]  = field(default_factory=list)
    sidecar:     bool         = False


@dataclass
class TypeRegister:
    format_version: str                = FORMAT_VERSION
    content_hash:   str                = ""
    types:          List[TypeDefinition] = field(default_factory=list)
    _doc:           object              = field(default=None, repr=False, compare=False)

    def get_type(self, type_id: str) -> Optional[TypeDefinition]:
        return next((t for t in self.types if t.id == type_id), None)


# ── (de)serialization ────────────────────────────────────────────────

def _constraint_to_dict(c: Constraint) -> dict:
    return {
        "kind": c.kind,
        "min": c.min, "max": c.max, "regex": c.regex,
        "values": list(c.values),
        "whenField": c.when_field, "whenValue": c.when_value,
        "thenRequired": c.then_required,
    }


def _constraint_from_dict(d: dict) -> Constraint:
    return Constraint(
        kind=d["kind"],
        min=d.get("min"), max=d.get("max"), regex=d.get("regex"),
        values=list(d.get("values", [])),
        when_field=d.get("whenField"), when_value=d.get("whenValue"),
        then_required=d.get("thenRequired"),
    )


def _field_to_dict(f: Field) -> dict:
    return {
        "id": f.id, "name": f.name, "description": f.description,
        "dataType": f.data_type.value if isinstance(f.data_type, DataType) else f.data_type,
        "required": f.required,
        "constraints": [_constraint_to_dict(c) for c in f.constraints],
    }


def _field_from_dict(d: dict) -> Field:
    return Field(
        id=d["id"], name=d["name"], description=d.get("description", ""),
        data_type=DataType(d.get("dataType", "text")),
        required=d.get("required", False),
        constraints=[_constraint_from_dict(c) for c in d.get("constraints", [])],
    )


def _type_to_dict(t: TypeDefinition) -> dict:
    return {
        "id": t.id, "name": t.name, "description": t.description,
        "fields": [_field_to_dict(f) for f in t.fields],
        # Always written, never omitted when False: the YAML merge keeps keys
        # absent from the new tree, so an omitted flag would leave a stale
        # `sidecar: true` behind after the user unticks it.
        "sidecar": t.sidecar,
    }


def _type_from_dict(d: dict) -> TypeDefinition:
    return TypeDefinition(
        id=d["id"], name=d["name"], description=d.get("description", ""),
        fields=[_field_from_dict(f) for f in d.get("fields", [])],
        sidecar=bool(d.get("sidecar", False)),
    )


def to_payload(reg: TypeRegister) -> dict:
    """Semantic content only (no formatVersion/contentHash) — used both for
    the ContentHash computation and as the merge source for the YAML doc."""
    return {"types": [_type_to_dict(t) for t in reg.types]}


def load(path: str) -> TypeRegister:
    doc = _yaml_io.load_document(path)
    if doc is None:
        return TypeRegister()
    reg = TypeRegister(
        format_version=str(doc.get("formatVersion", FORMAT_VERSION)),
        content_hash=str(doc.get("contentHash", "")),
        types=[_type_from_dict(t) for t in doc.get("types", [])],
    )
    reg._doc = doc
    return reg


def save(reg: TypeRegister, path: str) -> None:
    payload = to_payload(reg)
    reg.content_hash = _yaml_io.compute_hash_over(payload)
    root = {"formatVersion": reg.format_version, "contentHash": reg.content_hash, **payload}
    reg._doc = _yaml_io.merge_document(reg._doc, root)
    _yaml_io.dump_document(reg._doc, path)

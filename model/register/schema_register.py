"""
Schema-Register (C-01.1) — maßgebliche Beschreibung der Räume, der
Typverwendung je Raum und aller Verlinkungen. Verweist über ElementId auf
Typen aus dem Type-Register (C-01.2); ein Rückverweis existiert nicht.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from model.register import _yaml_io
from model.register.element_id import new_element_id
from model.register.types import (Cardinality, DEFAULT_LINK_TYPE, ElementRef,
                                   FORMAT_VERSION)


@dataclass
class Space:
    id:          str            = field(default_factory=new_element_id)
    name:        str            = "Space"
    description: str            = ""
    attributes:  Dict[str, str] = field(default_factory=dict)


@dataclass
class SpaceRelation:
    """`direction` is a documented, additive extension beyond the spec's
    SpaceRelation type (id/source/target/name/description only) — it lets
    the Kernstruktur-Editor (C-03.1) show dependency constraints between
    Spaces on the diagram. One of "none" (undirected), "sourceToTarget",
    "targetToSource", or "bidirectional"; independent of which end is
    `source` vs. `target` so it can be flipped without recreating the
    relation."""
    id:          str        = field(default_factory=new_element_id)
    source:      ElementRef = None   # Raum
    target:      ElementRef = None   # Raum
    name:        str        = "relates_to"
    description: str        = ""
    direction:   str        = "none"


@dataclass
class TypeUsage:
    id:       str            = field(default_factory=new_element_id)
    space:    ElementRef      = None
    type:     ElementRef      = None   # verweist nach C-01.2
    required: Optional[bool]  = None


@dataclass
class Link:
    """Endpoints are always TypeUsages, never Types (DM-4/W-3), and always
    TypeUsages of the *same* Space (LR-1) — cross-Space connections are
    SpaceRelations of the Kernstruktur instead (C-2). Several Links may
    share one TypeUsage pair as long as they differ in `link_type`, `name`
    or cardinality (LR-2), and source and target may be the same TypeUsage
    (self link, LR-4).

    `link_type` carries the Verlinkungsart (LR-3); its value set is still
    open (OP-A), so any non-empty string is accepted.

    `cardinality` is the spec's single Link.cardinality field (the
    constraint on the target end). `source_cardinality` is a documented,
    additive extension beyond the Schnittstellenbeschreibung — needed to
    keep the editor's familiar both-ends crow's-foot notation instead of
    the spec's single-ended multiplicity; see the compliance notes."""
    id:                  str          = field(default_factory=new_element_id)
    source:              ElementRef   = None   # TypeUsage
    target:              ElementRef   = None   # TypeUsage
    name:                str          = "relates_to"
    link_type:           str          = DEFAULT_LINK_TYPE
    description:         str          = ""
    source_cardinality:  Cardinality  = field(default_factory=lambda: Cardinality(min=1, max=1))
    cardinality:         Cardinality  = field(default_factory=lambda: Cardinality(min=0, max="unbounded"))
    cross_space:         bool         = False   # abgeleitet, zur Lesbarkeit mitgeführt


@dataclass
class SchemaRegister:
    format_version:  str                  = FORMAT_VERSION
    content_hash:    str                  = ""
    spaces:          List[Space]          = field(default_factory=list)
    space_relations: List[SpaceRelation]  = field(default_factory=list)
    type_usages:     List[TypeUsage]      = field(default_factory=list)
    links:           List[Link]           = field(default_factory=list)
    _doc:            object               = field(default=None, repr=False, compare=False)

    def get_space(self, space_id: str) -> Optional[Space]:
        return next((s for s in self.spaces if s.id == space_id), None)

    def get_type_usage(self, usage_id: str) -> Optional[TypeUsage]:
        return next((u for u in self.type_usages if u.id == usage_id), None)

    def get_link(self, link_id: str) -> Optional[Link]:
        return next((l for l in self.links if l.id == link_id), None)

    def usages_for_space(self, space_id: str) -> List[TypeUsage]:
        return [u for u in self.type_usages if u.space.id == space_id]

    def usage_of_type_in_space(self, space_id: str, type_id: str) -> Optional[TypeUsage]:
        """DM-8: at most one TypeUsage per Type per Space, so this is a
        lookup, not a list."""
        return next((u for u in self.type_usages
                     if u.space.id == space_id and u.type.id == type_id), None)

    def links_for_usage(self, usage_id: str) -> List[Link]:
        return [l for l in self.links
                if l.source.id == usage_id or l.target.id == usage_id]


# ── (de)serialization ────────────────────────────────────────────────

def _ref_to_dict(r: ElementRef) -> dict:
    return {"id": r.id, "name": r.name}


def _ref_from_dict(d: dict) -> ElementRef:
    return ElementRef(id=d["id"], name=d["name"])


def _cardinality_to_dict(c: Cardinality) -> dict:
    return {"min": c.min, "max": c.max}


def _cardinality_from_dict(d: dict) -> Cardinality:
    return Cardinality(min=d.get("min", 0), max=d.get("max", "unbounded"))


def _space_to_dict(s: Space) -> dict:
    return {"id": s.id, "name": s.name, "description": s.description,
            "attributes": dict(s.attributes)}


def _space_from_dict(d: dict) -> Space:
    return Space(id=d["id"], name=d["name"], description=d.get("description", ""),
                 attributes=dict(d.get("attributes", {})))


def _space_relation_to_dict(r: SpaceRelation) -> dict:
    return {"id": r.id, "source": _ref_to_dict(r.source), "target": _ref_to_dict(r.target),
            "name": r.name, "description": r.description, "direction": r.direction}


def _space_relation_from_dict(d: dict) -> SpaceRelation:
    return SpaceRelation(id=d["id"], source=_ref_from_dict(d["source"]),
                          target=_ref_from_dict(d["target"]),
                          name=d.get("name", ""), description=d.get("description", ""),
                          direction=d.get("direction", "none"))


def _type_usage_to_dict(u: TypeUsage) -> dict:
    d = {"id": u.id, "space": _ref_to_dict(u.space), "type": _ref_to_dict(u.type)}
    if u.required is not None:
        d["required"] = u.required
    return d


def _type_usage_from_dict(d: dict) -> TypeUsage:
    return TypeUsage(id=d["id"], space=_ref_from_dict(d["space"]),
                      type=_ref_from_dict(d["type"]), required=d.get("required"))


def _link_to_dict(l: Link) -> dict:
    return {
        "id": l.id, "source": _ref_to_dict(l.source), "target": _ref_to_dict(l.target),
        "name": l.name, "linkType": l.link_type, "description": l.description,
        "sourceCardinality": _cardinality_to_dict(l.source_cardinality),
        "cardinality": _cardinality_to_dict(l.cardinality),
        "crossSpace": l.cross_space,
    }


def _link_from_dict(d: dict) -> Link:
    return Link(id=d["id"], source=_ref_from_dict(d["source"]), target=_ref_from_dict(d["target"]),
                name=d.get("name", ""),
                link_type=d.get("linkType", DEFAULT_LINK_TYPE),
                description=d.get("description", ""),
                source_cardinality=_cardinality_from_dict(
                    d.get("sourceCardinality", {"min": 1, "max": 1})),
                cardinality=_cardinality_from_dict(
                    d.get("cardinality", {"min": 0, "max": "unbounded"})),
                cross_space=d.get("crossSpace", False))


def to_payload(reg: SchemaRegister) -> dict:
    return {
        "spaces":         [_space_to_dict(s) for s in reg.spaces],
        "spaceRelations": [_space_relation_to_dict(r) for r in reg.space_relations],
        "typeUsages":     [_type_usage_to_dict(u) for u in reg.type_usages],
        "links":          [_link_to_dict(l) for l in reg.links],
    }


def load(path: str) -> SchemaRegister:
    doc = _yaml_io.load_document(path)
    if doc is None:
        return SchemaRegister()
    reg = SchemaRegister(
        format_version=str(doc.get("formatVersion", FORMAT_VERSION)),
        content_hash=str(doc.get("contentHash", "")),
        spaces=[_space_from_dict(s) for s in doc.get("spaces", [])],
        space_relations=[_space_relation_from_dict(r) for r in doc.get("spaceRelations", [])],
        type_usages=[_type_usage_from_dict(u) for u in doc.get("typeUsages", [])],
        links=[_link_from_dict(l) for l in doc.get("links", [])],
    )
    reg._doc = doc
    return reg


def save(reg: SchemaRegister, path: str) -> None:
    payload = to_payload(reg)
    reg.content_hash = _yaml_io.compute_hash_over(payload)
    root = {"formatVersion": reg.format_version, "contentHash": reg.content_hash, **payload}
    reg._doc = _yaml_io.merge_document(reg._doc, root)
    _yaml_io.dump_document(reg._doc, path)

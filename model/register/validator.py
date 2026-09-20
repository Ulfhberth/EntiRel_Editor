"""
C-04 Schema-Validator — Prüfung des Registerpaares auf formale Gültigkeit
und innere Konsistenz (Metaschema-Struktur, referenzielle Integrität,
Eindeutigkeit, Redundanzkonsistenz, Raumgrenzen, Dokumentationspflicht).
Seiteneffektfrei (R-04.5): liest beide Register, verändert sie nicht.

Bewusst *kein* Prüfcode: mehrere Links zwischen demselben TypeUsage-Paar
sind ausdrücklich erlaubt (LR-2) und lösen kein Finding aus — ebenso wenig
wie ein Selbstlink (LR-4) oder eine unbekannte Verlinkungsart (LR-3/OP-A).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from ruamel.yaml.comments import CommentedMap, CommentedSeq

from model.register.schema_register import SchemaRegister
from model.register.type_register import TypeRegister
from model.register.types import ElementRef, FORMAT_VERSION, SourceLocation


@dataclass
class Finding:
    code:       str
    severity:   str                      # "F" | "W" | "H"
    element:    Optional[ElementRef] = None
    location:   SourceLocation       = field(default_factory=SourceLocation)
    message:    str                  = ""
    related_to: List[ElementRef]     = field(default_factory=list)


@dataclass
class ValidationReport:
    verdict:     str                 # "valid" | "validWithWarnings" | "invalid"
    checked_at:  str
    schema_hash: str
    type_hash:   str
    findings:    List[Finding]       = field(default_factory=list)
    counts:      Dict[str, int]      = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return self.verdict != "invalid"


def validate(schema: SchemaRegister, types: TypeRegister,
             schema_path: str = "", type_path: str = "") -> ValidationReport:
    findings: List[Finding] = []

    def add(code: str, severity: str, element_id: str = "", element_name: str = "",
            message: str = "") -> None:
        ref = ElementRef(id=element_id, name=element_name) if element_id else None
        loc = _location_of(schema._doc, element_id, schema_path) if element_id else \
              SourceLocation(file=schema_path)
        if element_id and loc.line == 0:
            alt = _location_of(types._doc, element_id, type_path)
            if alt.line != 0:
                loc = alt
        findings.append(Finding(code=code, severity=severity, element=ref,
                                 location=loc, message=message))

    # ── SYN: format version ────────────────────────────────────────────
    for reg, path in ((schema, schema_path), (types, type_path)):
        if reg.format_version != FORMAT_VERSION:
            findings.append(Finding(
                code="SYN-002", severity="F", location=SourceLocation(file=path),
                message=(f"Unsupported format version '{reg.format_version}', "
                          f"expected '{FORMAT_VERSION}'."),
            ))

    type_ids  = {t.id: t for t in types.types}
    space_ids = {s.id: s for s in schema.spaces}
    usage_ids = {u.id: u for u in schema.type_usages}

    # ── IDT: id uniqueness ─────────────────────────────────────────────
    def check_id_dupes(items, kind: str) -> None:
        seen: Dict[str, object] = {}
        for it in items:
            if it.id in seen:
                add("IDT-001", "F", it.id, getattr(it, "name", ""),
                    f"Duplicate {kind} id '{it.id}'.")
            seen[it.id] = it

    check_id_dupes(schema.spaces, "space")
    check_id_dupes(types.types, "type")
    check_id_dupes(schema.type_usages, "typeUsage")
    check_id_dupes(schema.links, "link")
    for t in types.types:
        check_id_dupes(t.fields, f"field of type '{t.name}'")

    # ── IDT: name uniqueness in scope ──────────────────────────────────
    def check_name_dupes(items, kind: str, scope: str = "") -> None:
        seen: Dict[str, object] = {}
        for it in items:
            key = it.name.strip().lower()
            if key and key in seen:
                add("IDT-002", "F", it.id, it.name, f"Duplicate {kind} name '{it.name}'{scope}.")
            seen[key] = it

    check_name_dupes(schema.spaces, "space")
    for t in types.types:
        check_name_dupes(t.fields, "field", f" in type '{t.name}'")

    # ── IDT: type name uniqueness per space (R-01.13 — the Type-Register
    #    itself carries no space info, so the same type name is allowed to
    #    exist in different spaces; only a collision within one space,
    #    seen via TypeUsage, is ambiguous) ──────────────────────────────
    usages_by_space: Dict[str, List] = {}
    for u in schema.type_usages:
        usages_by_space.setdefault(u.space.id, []).append(u)

    for space_id, usages in usages_by_space.items():
        space = space_ids.get(space_id)
        scope = f" in space '{space.name}'" if space else ""
        seen: Dict[str, object] = {}
        for u in usages:
            t = type_ids.get(u.type.id)
            if not t:
                continue
            key = t.name.strip().lower()
            if key and key in seen:
                add("IDT-002", "F", t.id, t.name, f"Duplicate type name '{t.name}'{scope}.")
            seen[key] = t

    # ── DUP: one TypeUsage per Type per Space (DM-8) ───────────────────
    #    Two TypeUsages of the same Type in one Space make every Link
    #    endpoint in that Space ambiguous, so this is a class-F error.
    for space_id, usages in usages_by_space.items():
        space = space_ids.get(space_id)
        scope = f" in space '{space.name}'" if space else ""
        seen_type_ids: Dict[str, object] = {}
        for u in usages:
            if u.type.id in seen_type_ids:
                t = type_ids.get(u.type.id)
                add("DUP-001", "F", u.id, u.type.name,
                    f"Type '{t.name if t else u.type.id}' already has a "
                    f"TypeUsage{scope}; at most one is allowed (DM-8).")
            seen_type_ids[u.type.id] = u

    # ── REF: referential integrity (R-01.12) ───────────────────────────
    for u in schema.type_usages:
        if u.type.id not in type_ids:
            add("REF-001", "F", u.id, u.type.name,
                f"TypeUsage references unknown type id '{u.type.id}'.")
        if u.space.id not in space_ids:
            add("REF-003", "F", u.id, u.space.name,
                f"TypeUsage references unknown space id '{u.space.id}'.")

    for l in schema.links:
        if l.source.id not in usage_ids:
            add("REF-002", "F", l.id, l.name,
                f"Link source references unknown typeUsage id '{l.source.id}'.")
        if l.target.id not in usage_ids:
            add("REF-002", "F", l.id, l.name,
                f"Link target references unknown typeUsage id '{l.target.id}'.")

    for r in schema.space_relations:
        if r.source.id not in space_ids:
            add("REF-004", "F", r.id, r.name,
                f"SpaceRelation source references unknown space id '{r.source.id}'.")
        if r.target.id not in space_ids:
            add("REF-004", "F", r.id, r.name,
                f"SpaceRelation target references unknown space id '{r.target.id}'.")

    # ── RED: redundant-name consistency (R-01.5 / D12) ─────────────────
    def check_redundant_name(ref: ElementRef, resolved_name: Optional[str],
                              owner_id: str, owner_name: str) -> None:
        if resolved_name is not None and ref.name != resolved_name:
            add("RED-001", "W", owner_id, owner_name,
                f"Redundant name '{ref.name}' no longer matches the referenced "
                f"element's current name '{resolved_name}'.")

    for u in schema.type_usages:
        t = type_ids.get(u.type.id)
        check_redundant_name(u.type, t.name if t else None, u.id, "")
        s = space_ids.get(u.space.id)
        check_redundant_name(u.space, s.name if s else None, u.id, "")
    for r in schema.space_relations:
        s = space_ids.get(r.source.id)
        check_redundant_name(r.source, s.name if s else None, r.id, r.name)
        t = space_ids.get(r.target.id)
        check_redundant_name(r.target, t.name if t else None, r.id, r.name)

    # ── SPC: Raumgrenzen — crossSpace-Flag muss den tatsächlichen
    #    Räumen der Verlinkungs-Endpunkte entsprechen ─────────────────
    for l in schema.links:
        su, tu = usage_ids.get(l.source.id), usage_ids.get(l.target.id)
        if su and tu and l.cross_space != (su.space.id != tu.space.id):
            add("SPC-001", "F", l.id, l.name,
                "crossSpace flag does not match the actual spaces of its endpoints.")

    # ── DOC: Pflichtbeschreibungen (R-01.4) ────────────────────────────
    for s in schema.spaces:
        if not s.description.strip():
            add("DOC-001", "W", s.id, s.name, "Space is missing its required description.")
    for t in types.types:
        if not t.description.strip():
            add("DOC-001", "W", t.id, t.name, "Type is missing its required description.")
    for l in schema.links:
        if not l.description.strip():
            add("DOC-001", "W", l.id, l.name, "Link is missing its required description.")

    # ── Hints: unused types ─────────────────────────────────────────────
    used_type_ids = {u.type.id for u in schema.type_usages}
    for t in types.types:
        if t.id not in used_type_ids:
            add("REF-010", "H", t.id, t.name, "Type is not used in any space.")

    findings.sort(key=lambda f: (f.location.file, f.location.line, f.location.column, f.code))

    counts = {
        "errors":   sum(1 for f in findings if f.severity == "F"),
        "warnings": sum(1 for f in findings if f.severity == "W"),
        "hints":    sum(1 for f in findings if f.severity == "H"),
    }
    verdict = ("invalid" if counts["errors"] else
               "validWithWarnings" if counts["warnings"] else "valid")

    return ValidationReport(
        verdict=verdict, checked_at=datetime.now(timezone.utc).isoformat(),
        schema_hash=schema.content_hash, type_hash=types.content_hash,
        findings=findings, counts=counts,
    )


# ── Source-location lookup in the loaded ruamel documents ──────────────

def _find_node_by_id(node, element_id: str):
    if isinstance(node, CommentedMap):
        if node.get("id") == element_id:
            return node
        for v in node.values():
            found = _find_node_by_id(v, element_id)
            if found is not None:
                return found
    elif isinstance(node, (CommentedSeq, list)):
        for item in node:
            found = _find_node_by_id(item, element_id)
            if found is not None:
                return found
    return None


def _location_of(doc, element_id: str, file_path: str) -> SourceLocation:
    if doc is None or not element_id:
        return SourceLocation(file=file_path, line=0, column=0)
    node = _find_node_by_id(doc, element_id)
    if node is None or not hasattr(node, "lc") or node.lc.line is None:
        return SourceLocation(file=file_path, line=0, column=0)
    return SourceLocation(file=file_path, line=node.lc.line + 1, column=node.lc.col + 1)

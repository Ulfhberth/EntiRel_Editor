"""
SaveLoadManager — Lebenszyklus und I/O for the Raumschema-Editor's register
pair + layout store (C-01/C-02), realizing C-06's essential contract
minimally: read the registers, run C-04, populate the in-memory model,
abort on class-F errors (R-06.2). No separate immutable SchemaRuntime query
API is built — this desktop app has no runtime consumer of the schema
besides the editor itself.

A "project" is identified by a base path stem; three sibling files are
read/written from it, so the register/layout separation (D3, R-01.9) is
real on disk while Save/Open stay a single user gesture:
    <stem>.schema-register.yaml   (C-01.1)
    <stem>.type-register.yaml     (C-01.2)
    <stem>.layout.json            (C-02)
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from PyQt6.QtCore import QObject

from model.schema.schema_editor_model import SchemaEditorModel
from model.register            import layout_store, schema_register, type_register, validator
from model.register.validator  import ValidationReport

_KNOWN_SUFFIXES = (".schema-register.yaml", ".type-register.yaml", ".layout.json")


class ValidationBlockedError(Exception):
    """Raised when C-04 rejects a save or load — class-F findings present.
    Nothing is written (on save) or applied to the model (on load)."""

    def __init__(self, report: ValidationReport):
        super().__init__(f"{report.counts.get('errors', 0)} validation error(s)")
        self.report = report


@dataclass
class ProjectPaths:
    schema: str
    types:  str
    layout: str

    @classmethod
    def from_stem(cls, stem: str) -> "ProjectPaths":
        return cls(
            schema=stem + ".schema-register.yaml",
            types =stem + ".type-register.yaml",
            layout=stem + ".layout.json",
        )


def stem_from_path(path: str) -> str:
    """Save/Open dialogs may point at any one of the sibling files, or a
    bare name — normalize to the shared stem either way."""
    for suffix in _KNOWN_SUFFIXES:
        if path.endswith(suffix):
            return path[: -len(suffix)]
    root, _ext = os.path.splitext(path)
    return root


class SaveLoadManager(QObject):

    def __init__(self, model: SchemaEditorModel, parent=None):
        super().__init__(parent)
        self._model = model

    # ── Lifecycle ──────────────────────────────────────────────────────

    def clear_all(self) -> None:
        self._model.clear()

    # ── I/O ────────────────────────────────────────────────────────────

    def save(self, stem: str) -> ValidationReport:
        paths = ProjectPaths.from_stem(stem)

        report = validator.validate(self._model.schema_register, self._model.type_register,
                                    paths.schema, paths.types)
        if not report.is_valid:
            raise ValidationBlockedError(report)

        schema_register.save(self._model.schema_register, paths.schema)
        type_register.save(self._model.type_register, paths.types)
        layout_store.save(self._model.layout_store, paths.layout)
        return report

    def load(self, stem: str) -> ValidationReport:
        paths = ProjectPaths.from_stem(stem)

        schema = schema_register.load(paths.schema)
        types  = type_register.load(paths.types)
        layout = layout_store.load(paths.layout)

        valid_ids = ({s.id for s in schema.spaces}
                     | {u.id for u in schema.type_usages}
                     | {l.id for l in schema.links})
        layout.discard_unknown(valid_ids)   # R-02.4

        report = validator.validate(schema, types, paths.schema, paths.types)
        if not report.is_valid:
            raise ValidationBlockedError(report)

        self._model.load_registers(types=types, schema=schema, layout=layout)
        return report

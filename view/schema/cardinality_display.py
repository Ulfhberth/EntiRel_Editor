"""
Translation between the editable Cardinality{min,max} struct (schema
semantics, C-01.1) and the small set of crow's-foot notation labels shown
in the UI (pure presentation). Kept as one shared helper so the properties
panel (editing) and the relationship graphics item (rendering) never drift
apart on what a label means.
"""
from __future__ import annotations

from model.schema.elements import Cardinality

CARDINALITY_LABELS = ["1", "N", "0..1", "0..N"]

_LABEL_TO_CARDINALITY = {
    "1":    Cardinality(min=1, max=1),
    "N":    Cardinality(min=1, max="unbounded"),
    "0..1": Cardinality(min=0, max=1),
    "0..N": Cardinality(min=0, max="unbounded"),
}


def label_to_cardinality(label: str) -> Cardinality:
    c = _LABEL_TO_CARDINALITY.get(label)
    return Cardinality(c.min, c.max) if c else Cardinality(min=0, max="unbounded")


def cardinality_to_label(c: Cardinality) -> str:
    for label, preset in _LABEL_TO_CARDINALITY.items():
        if c.min == preset.min and c.max == preset.max:
            return label
    return f"{c.min}..{c.max}"


def is_many(c: Cardinality) -> bool:
    return c.max == "unbounded" or (isinstance(c.max, int) and c.max > 1)


def is_optional(c: Cardinality) -> bool:
    return c.min == 0

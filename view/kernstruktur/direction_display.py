"""
Shared vocabulary for SpaceRelation.direction — used by both the
properties panel (editing) and the relation graphics item (rendering) so
they never drift apart on what a label means.
"""
from __future__ import annotations

DIRECTION_VALUES = ["none", "sourceToTarget", "targetToSource", "bidirectional"]

DIRECTION_LABELS = {
    "none":            "None (undirected)",
    "sourceToTarget":  "Source → Target",
    "targetToSource":  "Target → Source",
    "bidirectional":   "Bidirectional (↔)",
}

_LABEL_TO_VALUE = {label: value for value, label in DIRECTION_LABELS.items()}


def direction_to_label(direction: str) -> str:
    return DIRECTION_LABELS.get(direction, DIRECTION_LABELS["none"])


def label_to_direction(label: str) -> str:
    return _LABEL_TO_VALUE.get(label, "none")

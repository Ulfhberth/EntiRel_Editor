"""
Shared YAML round-trip plumbing for the two registers (C-01.1 / C-01.2).

Implements R-03.2 (idempotent serializer — a no-op edit reproduces the same
file), R-03.3/R-03.4 (untouched regions, comments and formatting survive a
save) and R-01.7 (deterministic element order) with one generic recursive
merge: dataclasses are converted to plain dict/list "new" trees, which are
then merged into the previously loaded ruamel document (or a fresh one) by
matching nested objects on their `id` field and reusing the matched node —
comments attached to unchanged or edited elements survive; only genuinely
new elements start out comment-free.
"""
from __future__ import annotations

import io
import json
from typing import Any, Optional

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

_yaml = YAML(typ="rt")
_yaml.indent(mapping=2, sequence=4, offset=2)
_yaml.preserve_quotes = True
_yaml.width = 100


def load_document(path: str) -> Optional[CommentedMap]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = _yaml.load(fh)
    except FileNotFoundError:
        return None
    return doc if isinstance(doc, CommentedMap) else None


def merge_document(existing: Optional[CommentedMap], new_root: dict) -> CommentedMap:
    merged = _sync_value(existing, new_root)
    assert isinstance(merged, CommentedMap)
    return merged


def dump_document(doc: CommentedMap, path: str) -> str:
    buf = io.StringIO()
    _yaml.dump(doc, buf)
    text = buf.getvalue()
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return text


def compute_hash_over(payload: dict) -> str:
    """Deterministic normalized representation for ContentHash — independent
    of YAML comments/formatting/key order, so re-formatting alone never
    changes the hash."""
    import hashlib
    normalized = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


# ── Generic recursive merge ────────────────────────────────────────────

def _sync_value(existing: Any, new: Any) -> Any:
    if isinstance(new, dict):
        target = existing if isinstance(existing, CommentedMap) else CommentedMap()
        for k, v in new.items():
            target[k] = _sync_value(target.get(k), v)
        return target

    if isinstance(new, list):
        if new and isinstance(new[0], dict) and "id" in new[0]:
            existing_by_id = {
                item["id"]: item
                for item in (existing or [])
                if isinstance(item, dict) and "id" in item
            }
            result = CommentedSeq()
            for new_item in new:
                prior = existing_by_id.get(new_item.get("id"))
                result.append(_sync_value(prior, new_item))
            return result
        # Scalar list, or list-of-objects without a stable id: replace wholesale.
        return CommentedSeq(new)

    return new

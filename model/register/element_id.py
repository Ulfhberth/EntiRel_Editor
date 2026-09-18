"""
ElementId generation — R-01.2: unveränderliche, raumübergreifend eindeutige,
lexikografisch sortierbare technische Identität.

26-character Crockford-Base32 encoding of a 48-bit millisecond timestamp
followed by 80 bits of randomness (ULID-shaped), so ids sort lexicographically
in creation order without needing a central counter.
"""
from __future__ import annotations

import secrets
import time

_CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ID_LENGTH = 26


def new_element_id() -> str:
    timestamp_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    randomness = secrets.randbits(80)
    value = (timestamp_ms << 80) | randomness
    value <<= 2  # 128 bits -> 130 bits so it divides evenly into 26 * 5-bit groups

    chars = [""] * _ID_LENGTH
    for i in range(_ID_LENGTH - 1, -1, -1):
        chars[i] = _CROCKFORD_ALPHABET[value & 0x1F]
        value >>= 5
    return "".join(chars)


def is_valid_element_id(value: str) -> bool:
    return (
        isinstance(value, str)
        and len(value) == _ID_LENGTH
        and all(c in _CROCKFORD_ALPHABET for c in value)
    )

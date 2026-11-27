from __future__ import annotations

import secrets
import time

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"


def _b32(n: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_ALPHABET[n & 31])
        n >>= 5
    return "".join(reversed(out))


def new_id(prefix: str) -> str:
    """Sortable, prefixed identifier: <prefix>_<time><random>."""
    ts = _b32(int(time.time() * 1000), 9)
    rnd = _b32(secrets.randbits(45), 9)
    return f"{prefix}_{ts}{rnd}"

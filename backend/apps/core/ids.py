"""UUID versión 7 (ordenable por tiempo). Python 3.12 no lo trae en la biblioteca estándar."""

import os
import time
import uuid


def uuid7() -> uuid.UUID:
    ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76  # versión
    value |= ((rand >> 62) & 0xFFF) << 64  # rand_a (12 bits)
    value |= 0b10 << 62  # variante RFC 4122
    value |= rand & ((1 << 62) - 1)  # rand_b
    return uuid.UUID(int=value)

"""Same hash as edge/ab_function.js (djb2, 32-bit) so tests can reason about the split."""


def djb2(s: str) -> int:
    h = 5381
    for ch in s:
        h = ((h << 5) + h + ord(ch)) & 0xFFFFFFFF
    return h


def variant_for(visitor: str) -> str:
    return "control" if djb2(visitor) % 2 == 0 else "treatment-v2"

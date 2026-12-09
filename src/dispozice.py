"""Disposition from free text: Czech style (2+kk, 3+1) or Slovak style (3-izbový, garsónka)."""
import re

_CZ_RE = re.compile(r"([1-6]\s*\+\s*(?:kk|k|[1-6]))", re.IGNORECASE)
_SK_RE = re.compile(r"\b([1-6](?:[,.]5)?)\s*[- ]?\s*izb", re.IGNORECASE)
_DVOJGARS_RE = re.compile(r"dvojgars|dvojgarz", re.IGNORECASE)
_GARS_RE = re.compile(r"gars[oó]n|garz[oó]n", re.IGNORECASE)
_SK_WORDS = [("jednoizb", "1"), ("dvojizb", "2"), ("trojizb", "3"), ("[sš]tvorizb", "4"), ("p[aä][tť]izb", "5")]
_SK_WORDS_RE = [(re.compile(p, re.IGNORECASE), n) for p, n in _SK_WORDS]


def detect(*texts) -> str:
    for text in texts:
        text = text or ""
        m = _CZ_RE.search(text)
        if m:
            return m.group(1).replace(" ", "")
        if _DVOJGARS_RE.search(text):
            return "dvojgarsónka"
        if _GARS_RE.search(text):
            return "garsónka"
        m = _SK_RE.search(text)
        if m:
            return f"{m.group(1).replace('.', ',')}-izbový"
        for regex, n in _SK_WORDS_RE:
            if regex.search(text):
                return f"{n}-izbový"
    return "neuvedené"


def rooms(dispozice: str):
    """Number of rooms for comparisons: garsónka = 1, '3-izbový' = 3, '2+1' = 2, else None."""
    if not dispozice or dispozice == "neuvedené":
        return None
    if "gars" in dispozice:
        return 1
    m = re.match(r"(\d)", dispozice)
    return int(m.group(1)) if m else None

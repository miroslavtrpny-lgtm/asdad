"""Keeps only whole flats in personal (OV) or cooperative (DV) ownership.

Sreality, iDNES, Realitymix and Bezrealitky filter ownership at the source;
Bazoš and Reas have no such filter, so listings that clearly say something
else (auction, co-ownership share, municipal flat, lease transfer, swap) are
dropped here. Unknown ownership is kept - most ads don't state it.
"""
import re

# Only checked in the title/URL: ordinary OV listings routinely mention
# "podíl na společných částech domu" or "výměna oken" in the description.
_TITLE_ONLY = [
    (r"pod[ií]l|podiel|spoluvlastn|ide[aá]ln[íiy]|\b\d\s*/\s*\d\b", "podiel"),
    (r"v[yý]m[ěe]n|vym[ěe]n[íi]m", "výmena"),
    (r"(?:obecn|st[aá]tn|št[aá]tn)[íiýy]\w*\s+byt|n[aá]jomn[ýy]\w*\s+byt", "obecný/nájomný byt"),
    (r"nebytov", "nebytový priestor"),
    (r"rodinn[ýyé]\s+d[oů]m", "rodinný dom"),
    (r"do[žz]ivotn|do[žz]it[íi]", "doživotné bývanie"),
]
_ANYWHERE = [
    (r"dra[žz]b|drazb", "dražba"),
    (r"p[řr]evod\s+n[aá]jm|p[řr]evod\s+n[aá]jemn[íi]\s+smlouv|prevod\s+n[aá]jomn|odstupn[ée]", "prevod nájmu"),
]
_TITLE_ONLY_RE = [(re.compile(p, re.IGNORECASE), label) for p, label in _TITLE_ONLY]
_ANYWHERE_RE = [(re.compile(p, re.IGNORECASE), label) for p, label in _ANYWHERE]
_OSOBNI_RE = re.compile(r"osobn\w*\s+vlastn[ií]ctv", re.IGNORECASE)
_DRUZSTEVNI_RE = re.compile(r"dru[žz]stevn", re.IGNORECASE)


def excluded_reason(title: str, url: str = "", description: str = ""):
    head = f"{title or ''} {(url or '').replace('/', ' ')}"
    for regex, label in _TITLE_ONLY_RE:
        if regex.search(head):
            return label
    for regex, label in _ANYWHERE_RE:
        if regex.search(f"{head} {description or ''}"):
            return label
    return None


def detect(text: str) -> str:
    text = text or ""
    if _OSOBNI_RE.search(text) or re.search(r"\bOV\b", text):
        return "osobné"
    if _DRUZSTEVNI_RE.search(text) or re.search(r"\bDV\b", text):
        return "družstevné"
    return "neuvedené"

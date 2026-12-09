"""Foreign (non-Slovak) listings that Slovak portals mix in - mostly holiday
apartments in Egypt, Bulgaria, Croatia... Matched as Slovak country nouns."""
import re

_SK_FOREIGN = [
    "zahraničie", "zahranicie", "egypt", "hurghad", "bulharsko", "taliansko", "chorvátsko", "chorvatsko",
    "španielsko", "spanielsko", "grécko", "grecko", "turecko", "albánsko", "albansko", "čierna hora",
    "slovinsko", "rakúsko", "rakusko", "nemecko", "maďarsko", "madarsko", "česko", "česká republika",
    "poľsko", "polsko", "cyprus", "gruzínsko", "gruzinsko", "dubaj", "emiráty", "emiraty", "thajsko",
    "bali", "indonézia", "oman", "omán", "srbsko", "bosna", "macedónsko", "portugalsko", "francúzsko",
    "tenerife", "kanárske",
]
_SK_FOREIGN_RE = re.compile("|".join(re.escape(w) for w in _SK_FOREIGN), re.IGNORECASE)


def is_foreign_sk(text: str) -> bool:
    return bool(_SK_FOREIGN_RE.search(text or ""))

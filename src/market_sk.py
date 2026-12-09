"""Rough market comparison for Slovak listings, from Nehnuteľnosti.sk.

Same idea as market.py (Czech, from Sreality), but sharper: Nehnuteľnosti.sk
can search one room count within one district, for sale and for rent, so the
comparison is "same number of rooms, same okres". It is still a comparison
with current asking prices, not a valuation from real sale prices.
"""
import re
import statistics
import time

import requests

from . import dispozice as dispozice_mod
from . import nehnutelnosti
from .market import _slugify

MIN_COMPS = 3
MAX_COMP_PAGES = 3

_OKRES_RE = re.compile(r"okres\s+([^,()]+)", re.IGNORECASE)
_RENT_IN_DESCRIPTION_RE = re.compile(
    r"(?:n[aá]jom(?:n[eé])?|pren[aá]jom)[^.\n]{0,25}?(\d[\d\s]{1,5})\s*(?:€|eur)", re.IGNORECASE
)


def _locality_slugs(listing: dict) -> list:
    """Obec najprv (presnejšie porovnanie), okres ako záloha keď je v obci málo bytov."""
    address = re.sub(r"\d{3}\s?\d{2}", "", listing.get("address") or "")  # PSČ z Bazoša
    okres = _OKRES_RE.search(address)
    parts = [p.strip() for p in address.split(",") if p.strip() and not p.strip().lower().startswith("okres")]
    city = parts[-1] if parts else ""
    slugs = [_slugify(city)] if city else []
    if okres:
        slugs.append("okres-" + _slugify(okres.group(1)))
    elif city and listing.get("source") == "bazos_sk":
        # Bazoš píše okresné mesto (podľa PSČ), nie skutočnú obec - okres je presnejší
        slugs.insert(0, "okres-" + _slugify(city))
    return [s for s in dict.fromkeys(slugs) if s]


def _category_slug(listing: dict):
    dispozice = listing.get("dispozice") or ""
    rooms = dispozice_mod.rooms(dispozice)
    if rooms is None:
        return None
    if "gars" in dispozice:
        return "garsonky"
    return "5-a-viac-izbove-byty" if rooms >= 5 else f"{rooms}-izbove-byty"


def _comps_in(listing: dict, transaction: str, locality: str, category: str):
    found = {}
    for page in range(1, MAX_COMP_PAGES + 1):
        params = {"page": page} if page > 1 else {}
        resp = requests.get(f"{nehnutelnosti.BASE_URL}/vysledky/{category}/{locality}/{transaction}",
                            params=params, headers=nehnutelnosti.HEADERS, timeout=30)
        if resp.status_code != 200:
            break
        # neznáma lokalita presmeruje na celé Slovensko - také porovnanie nemá zmysel
        if f"/{locality}/" not in resp.url:
            return []
        page_items = [l for l in nehnutelnosti.parse_page(resp.text) if l["id"] not in found]
        if not page_items:
            break
        found.update((l["id"], l) for l in page_items)
        time.sleep(0.5)
    # novostavby majú inú cenovú hladinu ako staršie byty v našom rozsahu
    return [l for l in found.values() if l["id"] != listing.get("id") and not l.get("new_build")]


def _comps(listing: dict, transaction: str):
    category = _category_slug(listing)
    if not category:
        return []
    for locality in _locality_slugs(listing):
        comps = _comps_in(listing, transaction, locality, category)
        if len(comps) >= MIN_COMPS:
            return comps
    return []


def estimate_value(listing: dict):
    comps = [c["price"] / c["surface_m2"] for c in _comps(listing, "predaj")
             if c.get("surface_m2") and c["surface_m2"] >= 10 and c["price"] >= 5_000]
    if len(comps) < MIN_COMPS:
        return None
    median_price_per_m2 = statistics.median(comps)
    surface_m2 = listing.get("surface_m2")
    estimated_value = round(median_price_per_m2 * surface_m2 / 500) * 500 if surface_m2 else None
    if estimated_value:
        ratio = listing["price"] / estimated_value
        if ratio <= 0.7:
            verdict = "pravdepodobne dobrá kúpa (výrazne pod odhadom okolia)"
        elif ratio >= 1.3:
            verdict = "pravdepodobne predražené (výrazne nad odhadom okolia)"
        else:
            verdict = "približne zodpovedá okoliu"
    else:
        verdict = "neuvedené (chýba plocha bytu na prepočet)"
    return {
        "comps_count": len(comps),
        "median_price_per_m2": round(median_price_per_m2),
        "estimated_value": estimated_value,
        "verdict": verdict,
    }


def estimate_rent(listing: dict, description: str = ""):
    match = _RENT_IN_DESCRIPTION_RE.search(description or "")
    if match:
        amount = int(re.sub(r"\s", "", match.group(1)))
        if 100 <= amount <= 5_000:
            return {"source": "z popisu inzerátu", "value": amount}
    rents = sorted(c["price"] for c in _comps(listing, "prenajom") if 100 <= c["price"] <= 5_000)
    if len(rents) < MIN_COMPS:
        return None
    low, high = rents[len(rents) // 4], rents[(len(rents) * 3) // 4]
    if low == high:
        high = rents[-1]
    return {"source": "odhad z okolia", "low": round(low, -1), "high": round(high, -1), "comps_count": len(rents)}

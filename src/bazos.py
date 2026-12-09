import re
import time

import requests
from bs4 import BeautifulSoup

from . import dispozice as dispozice_mod

BASE_URL = "https://reality.bazos.cz"
SEARCH_PATH = "/prodam/byt/"
PAGE_SIZE = 20

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_DISPOZICE_RE = re.compile(r"([1-6]\s*\+\s*(?:kk|k|[1-6]))", re.IGNORECASE)
_ID_RE = re.compile(r"/inzerat/(\d+)/")
_SURFACE_RE = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*m(?:2|²)\b", re.IGNORECASE)


def _parse_price(text: str):
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def _parse_surface(*texts):
    for text in texts:
        m = _SURFACE_RE.search(text or "")
        if m:
            return round(float(m.group(1).replace(",", ".")))
    return None


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 60, delay: float = 1.0,
                   base_url: str = BASE_URL, search_path: str = SEARCH_PATH, page_size: int = PAGE_SIZE,
                   source: str = "bazos"):
    """Scrapes Bazoš flats for sale (reality.bazos.cz, or reality.bazos.sk via
    base_url) filtered to min_price <= price <= max_price. Returns a list of dicts."""
    listings = []
    seen_ids = set()  # "TOP" inzeráty sa opakujú na viacerých stranách
    offset = 0
    while offset < max_pages * page_size:
        params = {
            "hledat": "",
            "rubriky": "reality",
            "hlokalita": "",
            "humkreis": 0,
            "cenaod": min_price or "",
            "cenado": max_price,
            "Submit": "Hledat",
            "order": "",
            "crp": offset,
            "kitx": "ano",
        }
        resp = requests.get(base_url + search_path, params=params, headers=HEADERS, timeout=20)
        if resp.status_code == 404:  # za poslednou stranou
            break
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        cards = soup.select("div.inzeraty.inzeratyflex")
        if not cards:
            break

        new_on_page = 0
        for card in cards:
            link_el = card.select_one(".inzeratynadpis h2.nadpis a")
            if not link_el or not link_el.get("href"):
                continue
            href = link_el["href"]
            id_match = _ID_RE.search(href)
            if not id_match:
                continue
            listing_id = id_match.group(1)
            if listing_id in seen_ids:
                continue
            seen_ids.add(listing_id)
            new_on_page += 1

            title = link_el.get_text(strip=True)
            desc_el = card.select_one(".popis")
            description = desc_el.get_text(strip=True) if desc_el else ""

            if re.search(r"v[yý]m[ěe]n|vym[eě]n[íi]m", title, re.IGNORECASE):
                continue  # bytová výměna, nie predaj - nemá skutočnú cenu

            price_el = card.select_one(".inzeratycena")
            price = _parse_price(price_el.get_text() if price_el else "")
            # bez min_price aspoň 50 000 Kč - nižšie ceny sú symbolické (výmena, dohodou);
            # pri eurách (bazos.sk) to robí samotné min_price
            floor = min_price or 50_000
            if price is None or price < floor or price > max_price:
                continue

            loc_el = card.select_one(".inzeratylok")
            loc_text = loc_el.get_text(separator=" ", strip=True) if loc_el else ""
            city = loc_text.split(" ")[0] if loc_text else ""
            if "zahran" in city.lower():
                continue

            dispozice = dispozice_mod.detect(title, description)
            surface_m2 = _parse_surface(title, description)

            listings.append(
                {
                    "source": source,
                    "id": listing_id,
                    "title": title,
                    "price": price,
                    "address": loc_text or "neuvedené",
                    "dispozice": dispozice,
                    "surface_m2": surface_m2,
                    "url": base_url + href,
                    "description": description,
                }
            )

        # neskončiť pri strane s 39 z 40 kartami (vynechaná reklama) - až keď nič nové nepribudne
        if not new_on_page:
            break
        offset += page_size
        time.sleep(delay)

    return listings


def fetch_full_description(url: str, timeout: int = 20) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    el = soup.select_one(".popisdetail")
    return el.get_text(strip=True) if el else ""

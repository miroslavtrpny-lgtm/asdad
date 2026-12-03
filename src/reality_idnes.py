import re
import time

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://reality.idnes.cz"
SEARCH_PATH = "/s/prodej/byty/"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_DISPOZICE_RE = re.compile(r"([1-6]\s*\+\s*(?:kk|k|[1-6]))", re.IGNORECASE)
_ID_RE = re.compile(r"/detail/[^/]+/[^/]+/[^/]+/([0-9a-f]+)/?$")
_SURFACE_RE = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*m(?:2|²)\b", re.IGNORECASE)

# reality.idnes.cz miesi medzi "byty" aj zahraničné ponuky (Egypt, Bulharsko,
# Itálie...), ktoré numericky prejdú cenovým filtrom - adresa u nich vždy
# končí názvom krajiny, u českých inzerátov nikdy.
_FOREIGN_COUNTRIES = [
    "egypt", "bulharsko", "itálie", "chorvatsko", "španělsko", "řecko",
    "turecko", "albánie", "černá hora", "slovinsko", "francie",
    "portugalsko", "rakousko", "německo", "slovensko", "polsko",
    "maďarsko", "omán", "thajsko", "indonésie", "bali", "dubaj",
    "emiráty", "kypr", "makedonie", "srbsko", "bosna",
]


def _parse_price(text: str):
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def _is_foreign(address: str) -> bool:
    lowered = (address or "").lower()
    return any(country in lowered for country in _FOREIGN_COUNTRIES)


def _parse_surface(text: str):
    m = _SURFACE_RE.search(text or "")
    return round(float(m.group(1).replace(",", "."))) if m else None


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 30, delay: float = 1.0):
    """Scrapes reality.idnes.cz search results (sale, flats) filtered to
    min_price <= price <= max_price. Paging only works on the canonical
    "cena-..." URL (?page=N, zero-based), not together with f[...] params."""
    price_path = f"cena-nad-{min_price}-do-{max_price}/" if min_price else f"cena-do-{max_price}/"
    listings = []
    seen_ids = set()
    for page in range(max_pages):
        params = {"vlastnictvi": "osobni|druzstevni"}
        if page:
            params["page"] = page
        resp = requests.get(BASE_URL + SEARCH_PATH + price_path, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        cards = soup.select("div.c-products__item")
        if not cards:
            break

        new_on_page = 0
        for card in cards:
            if "c-products__item-advertisment" in card.get("class", []):
                continue
            link_el = card.select_one("a.c-products__link")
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

            title_el = card.select_one("h2.c-products__title")
            title = title_el.get_text(" ", strip=True) if title_el else ""

            address_el = card.select_one("p.c-products__info")
            address = address_el.get_text(strip=True) if address_el else "neuvedené"
            if _is_foreign(address):
                continue

            price_el = card.select_one("p.c-products__price strong")
            price = _parse_price(price_el.get_text() if price_el else "")
            floor = max(min_price, 50_000)
            if price is None or price < floor or price > max_price:
                continue

            disp_match = _DISPOZICE_RE.search(title)
            dispozice = disp_match.group(1).replace(" ", "") if disp_match else "neuvedené"
            surface_m2 = _parse_surface(title)

            listings.append(
                {
                    "source": "reality_idnes",
                    "id": listing_id,
                    "title": title,
                    "price": price,
                    "address": address,
                    "dispozice": dispozice,
                    "surface_m2": surface_m2,
                    "url": href,
                    "description": "",
                }
            )

        if not new_on_page:
            break
        time.sleep(delay)

    return listings


def fetch_full_description(url: str, timeout: int = 20) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    el = soup.select_one("div.b-desc")
    return el.get_text("\n", strip=True) if el else ""

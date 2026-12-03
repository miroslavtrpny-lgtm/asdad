import re
import time

import requests
from bs4 import BeautifulSoup

from .reality_idnes import _is_foreign, _parse_surface

BASE_URL = "https://realitymix.cz"
SEARCH_PATH = "/vyhledavani/byty-prodej.html"
PAGE_SIZE = 20

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_DISPOZICE_RE = re.compile(r"([1-6]\s*\+\s*(?:kk|k|[1-6]))", re.IGNORECASE)
_ID_RE = re.compile(r"-(\d+)\.html")
_SHARE_RE = re.compile(r"pod[ií]l", re.IGNORECASE)


def _parse_price(text: str):
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 10, delay: float = 1.0):
    """Scrapes realitymix.cz sale listings for flats, min_price <= price <= max_price.
    Co-ownership shares ("podíl 1/2") are skipped: they are not whole flats and
    would distort price-per-m2 comparisons."""
    listings = []
    seen_ids = set()
    for page in range(1, max_pages + 1):
        params = {"form[cena_normalizovana__to]": max_price, "form[vlastnictvi][]": [1, 2]}  # 1 osobní, 2 družstevní
        if min_price:
            params["form[cena_normalizovana__from]"] = min_price
        if page > 1:
            params["stranka"] = page
        resp = requests.get(BASE_URL + SEARCH_PATH, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        cards = soup.select("div.advert-item__content-data")
        if not cards:
            break

        new_on_page = 0
        for card in cards:
            link_el = card.select_one("h2 a")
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

            title = link_el.get_text(" ", strip=True)
            if _SHARE_RE.search(href) or _SHARE_RE.search(title):
                continue

            addr_el = card.select_one("p.text-slate-500")
            address = addr_el.get_text(" ", strip=True) if addr_el else "neuvedené"
            if _is_foreign(address):
                continue

            price_el = card.select_one("div.text-xl span")
            price = _parse_price(price_el.get_text() if price_el else "")
            floor = max(min_price, 50_000)
            if price is None or price < floor or price > max_price:
                continue

            disp_match = _DISPOZICE_RE.search(title)
            dispozice = disp_match.group(1).replace(" ", "") if disp_match else "neuvedené"

            listings.append(
                {
                    "source": "realitymix",
                    "id": listing_id,
                    "title": title,
                    "price": price,
                    "address": address,
                    "dispozice": dispozice,
                    "surface_m2": _parse_surface(title),
                    "url": href,
                    "description": "",
                }
            )

        if len(cards) < PAGE_SIZE or new_on_page == 0:
            break
        time.sleep(delay)

    return listings


def fetch_full_description(url: str, timeout: int = 20) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    blocks = [el.get_text(" ", strip=True) for el in soup.select("div[class*=description]")]
    return max(blocks, key=len) if blocks else ""

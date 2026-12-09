"""Bazar.sk (reality.bazar.sk) - small private classifieds. Its price filter is
ignored by the site and sale/rent ads are mixed, so both are filtered here."""
import re
import time

import requests
from bs4 import BeautifulSoup

from . import dispozice as dispozice_mod
from .foreign import is_foreign_sk
from .reality_idnes import _parse_surface

SEARCH_URL = "https://reality.bazar.sk/byty/"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_ID_RE = re.compile(r"reality\.bazar\.sk/(\d{6,})-")


def _text(el) -> str:
    return el.get_text(" ", strip=True) if el else ""


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 10, delay: float = 1.0):
    listings = []
    seen_ids = set()
    for page in range(1, max_pages + 1):
        params = {"p[page]": page} if page > 1 else {}
        # z GitHub serverov sa Bazar.sk nedá pripojiť - krátke čakanie na spojenie, nech to nebrzdí beh
        resp = requests.get(SEARCH_URL, params=params, headers=HEADERS, timeout=(8, 30))
        resp.raise_for_status()

        new_on_page = 0
        for desc in BeautifulSoup(resp.text, "lxml").select("div.hmr-card-desc"):
            card = desc.find_parent("div", class_="hmr-col-hl") or desc.parent
            link = next((a for a in card.select("a[href]") if _ID_RE.search(a["href"])), None)
            if not link:
                continue
            listing_id = _ID_RE.search(link["href"]).group(1)
            if listing_id in seen_ids:
                continue
            seen_ids.add(listing_id)
            new_on_page += 1

            if _text(desc.select_one(".condition")).lower() != "predaj":
                continue
            digits = re.sub(r"[^\d]", "", _text(desc.select_one(".price-highlighted, .price")))
            price = int(digits) if digits else None
            if price is None or price < min_price or price > max_price:
                continue
            title = _text(desc.select_one(".offer-title"))
            location = _text(desc.select_one(".location"))
            if is_foreign_sk(f"{title} {location}"):
                continue

            listings.append(
                {
                    "source": "bazar_sk",
                    "id": listing_id,
                    "title": title,
                    "price": price,
                    "address": location or "neuvedené",
                    "dispozice": dispozice_mod.detect(title),
                    "surface_m2": _parse_surface(title),
                    "url": link["href"],
                    "description": "",
                }
            )

        if not new_on_page:
            break
        time.sleep(delay)
    return listings


def fetch_full_description(url: str, timeout: int = 30) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    blocks = [_text(el) for el in BeautifulSoup(resp.text, "lxml").select("div[class*=description]")]
    return max(blocks, key=len) if blocks else ""

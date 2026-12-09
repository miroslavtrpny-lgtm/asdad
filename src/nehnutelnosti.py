"""Nehnuteľnosti.sk (United Classifieds / Ringier). Also covers Reality.sk and
Byty.sk, which show the same listings with the same IDs.

The site is a Next.js app: listing data comes from the React flight payload
(self.__next_f), which holds schema.org Product/Offer objects (url, price,
floor size, description) and analytics items (city, district) per listing.
"""
import json
import re
import time

import requests
from bs4 import BeautifulSoup

from . import dispozice as dispozice_mod
from .foreign import is_foreign_sk

BASE_URL = "https://www.nehnutelnosti.sk"
SEARCH_PATH = "/vysledky/byty/predaj"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_FLIGHT_RE = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', re.S)
_ID_RE = re.compile(r"/detail/([A-Za-z0-9_-]+)/")
_ADDRESS_RE = re.compile(r'"address":\{"location":"([^"]*)"\}.{0,600}?"id":"([A-Za-z0-9_-]{8,})"', re.S)
_DECODER = json.JSONDecoder()


def flight(html: str) -> str:
    return "".join(json.loads(f'"{chunk}"') for chunk in _FLIGHT_RE.findall(html))


def _schema_listings(text: str) -> dict:
    """{id: schema.org Product/Offer dict} for every listing object in the payload."""
    found = {}

    def walk(obj):
        if isinstance(obj, dict):
            url = obj.get("url")
            if isinstance(url, str) and "/detail/" in url and "priceSpecification" in obj:
                m = _ID_RE.search(url)
                if m:
                    found.setdefault(m.group(1), obj)
            for value in obj.values():
                walk(value)
        elif isinstance(obj, list):
            for value in obj:
                walk(value)

    for m in re.finditer(r'\{"@context"|\{"@type"', text):
        try:
            obj, _ = _DECODER.raw_decode(text, m.start())
        except ValueError:
            continue
        walk(obj)
    return found


def _gtm_locations(text: str) -> dict:
    """{id: "city, okres X"} from the analytics items list."""
    i = text.find('"advertisementGtmItems":[')
    if i < 0:
        return {}
    try:
        items, _ = _DECODER.raw_decode(text, i + len('"advertisementGtmItems":'))
    except ValueError:
        return {}
    out = {}
    for item in items:
        loc = item.get("location") or {}
        parts = [p for p in (loc.get("city"), loc.get("district")) if p]
        out[item.get("id")] = (", ".join(dict.fromkeys(parts)), loc.get("country"))
    return out


def parse_page(html: str) -> list:
    """All listings on one results page, unfiltered (also used for price comparisons)."""
    text = flight(html)
    schema = _schema_listings(text)
    gtm = _gtm_locations(text)
    addresses = {listing_id: loc for loc, listing_id in _ADDRESS_RE.findall(text)}
    listings = []
    for listing_id, obj in schema.items():
        try:
            price = int(float(obj["priceSpecification"]["price"]))
        except (KeyError, TypeError, ValueError):
            continue
        title = obj.get("name") or ""
        area = (obj.get("floorSize") or {}).get("value")
        gtm_location, country = gtm.get(listing_id, ("", None))
        listings.append(
            {
                "source": "nehnutelnosti",
                "id": listing_id,
                "title": title,
                "price": price,
                "address": addresses.get(listing_id) or gtm_location or "neuvedené",
                "dispozice": dispozice_mod.detect(obj.get("category"), title),
                "surface_m2": round(area) if area else None,
                "url": obj["url"],
                "description": obj.get("description") or "",
                "new_build": obj.get("itemCondition") == "NewCondition",
                "foreign": (country not in (None, "Slovensko")) or is_foreign_sk(f"{title} {addresses.get(listing_id, '')}"),
            }
        )
    return listings


def total_count(html: str):
    m = re.search(r'"totalCount":(\d+)', flight(html))
    return int(m.group(1)) if m else None


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 30, delay: float = 1.0):
    listings = []
    seen_ids = set()
    for page in range(1, max_pages + 1):
        params = {"priceTo": max_price}
        if min_price:
            params["priceFrom"] = min_price
        if page > 1:
            params["page"] = page
        resp = requests.get(BASE_URL + SEARCH_PATH, params=params, headers=HEADERS, timeout=30)
        if resp.status_code == 404:  # za poslednou stranou vracia 404
            break
        resp.raise_for_status()
        page_listings = [l for l in parse_page(resp.text) if l["id"] not in seen_ids]
        if not page_listings:
            break
        for listing in page_listings:
            seen_ids.add(listing["id"])
            if min_price <= listing["price"] <= max_price and not listing["foreign"]:
                listings.append(listing)
        time.sleep(delay)
    return listings


def fetch_full_description(url: str, timeout: int = 30) -> str:
    # Úplný popis je už vo výsledkoch vyhľadávania (listing["description"]); detail
    # stránky dáva len skrátený og:description, preto nič nesťahujeme.
    return ""

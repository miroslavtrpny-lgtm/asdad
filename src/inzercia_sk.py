"""Inzercia.sk - general classifieds with a large real-estate section, read
through the JSON API the site itself uses (/api/classified)."""
import json
import re
import time

import requests

from . import dispozice as dispozice_mod
from .foreign import is_foreign_sk
from .reality_idnes import _parse_surface

BASE_URL = "https://www.inzercia.sk"
FLATS_CATEGORY_ID = 287  # Reality > Byty (všetky podkategórie podľa izieb)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_RENT_RE = re.compile(r"pren[aá]j|n[aá]jom\b|podn[aá]jom", re.IGNORECASE)


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 30, delay: float = 1.0):
    listings = []
    for page in range(1, max_pages + 1):
        params = {"category": FLATS_CATEGORY_ID, "type": "offer", "priceTo": max_price, "page": page}
        if min_price:
            params["priceFrom"] = min_price
        resp = requests.get(f"{BASE_URL}/api/classified", params=params, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        for item in data.get("classifieds", []):
            price = (item.get("price") or {}).get("current")
            if not isinstance(price, (int, float)) or price < min_price or price > max_price:
                continue
            title = item.get("title") or ""
            location = (item.get("location") or {}).get("name") or ""
            if _RENT_RE.search(title) or is_foreign_sk(f"{title} {location}"):
                continue
            category = (item.get("category") or {}).get("name") or ""
            description = item.get("description") or ""
            listings.append(
                {
                    "source": "inzercia_sk",
                    "id": item["id"],
                    "title": title,
                    "price": int(price),
                    "address": location or "neuvedené",
                    "dispozice": dispozice_mod.detect(category, title),
                    "surface_m2": _parse_surface(f"{title} {description}"),
                    "url": f"{BASE_URL}/{item.get('slug', '')}-id{item['id']}",
                    "description": description,
                }
            )
        meta = data.get("meta") or {}
        if page >= (meta.get("last_page") or 0):
            break
        time.sleep(delay)
    return listings


def fetch_full_description(url: str, timeout: int = 30) -> str:
    resp = requests.get(url, headers={**HEADERS, "Accept": "text/html"}, timeout=timeout)
    resp.raise_for_status()
    m = _NEXT_DATA_RE.search(resp.text)
    if not m:
        return ""
    best = ""

    def walk(obj):
        nonlocal best
        if isinstance(obj, dict):
            for key, value in obj.items():
                if key == "description" and isinstance(value, str) and len(value) > len(best):
                    best = value
                walk(value)
        elif isinstance(obj, list):
            for value in obj:
                walk(value)

    walk(json.loads(m.group(1)))
    return best

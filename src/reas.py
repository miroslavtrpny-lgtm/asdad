import json
import re

import requests

BASE_URL = "https://www.reas.cz"
SEARCH_PATH = "/prodej/byty"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_SHARE_RE = re.compile(r"pod[ií]l", re.IGNORECASE)


def _page_props(html: str):
    m = _NEXT_DATA_RE.search(html)
    return json.loads(m.group(1))["props"]["pageProps"] if m else None


def fetch_listings(max_price: int, min_price: int = 0, **_ignored):
    """Reas.cz only exposes the 10 newest flat ads server-side (no price filter
    or pagination), so this is a "what was just posted" feed: it catches new
    ads when polled often, but it is not a full database."""
    resp = requests.get(BASE_URL + SEARCH_PATH, params={"sort": "newest"}, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    props = _page_props(resp.text)
    if not props:
        return []

    listings = []
    for ad in (props.get("adsListResult") or {}).get("data", []):
        price = ad.get("price")
        floor = max(min_price, 50_000)
        if not price or price < floor or price > max_price:
            continue
        link = ad.get("link") or ""
        if _SHARE_RE.search(link):
            continue
        disposition = ad.get("disposition") or "neuvedené"
        area = ad.get("utilityArea") or ad.get("displayArea")
        address = ad.get("formattedLocation") or ad.get("formattedAddress") or "neuvedené"
        listings.append(
            {
                "source": "reas",
                "id": ad["_id"],
                "title": f"Prodej bytu {disposition}{f' {area} m²' if area else ''}",
                "price": price,
                "address": address,
                "dispozice": disposition,
                "surface_m2": area,
                "url": link,
                "description": "",
            }
        )
    return listings


def fetch_full_description(url: str, timeout: int = 20) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    props = _page_props(resp.text)
    if not props:
        return ""
    return (props.get("adEstateDetail") or {}).get("description") or ""

import re
import time

import requests
from bs4 import BeautifulSoup

from .reality_idnes import _is_foreign, _parse_surface

SEARCH_URL = "https://byty.hyperinzerce.cz/byty-prodej"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_DISPOZICE_RE = re.compile(r"([1-6]\s*\+\s*(?:kk|k|[1-6]))", re.IGNORECASE)
_ID_RE = re.compile(r"/inzerat/(\d+)-")


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 10, delay: float = 1.0):
    """Private-seller classifieds (like Bazoš). The card only shows the region,
    the town is usually in the title. "poptavka" ads are people looking for a
    flat, not selling one, so they are skipped."""
    listings = []
    seen_ids = set()
    for page in range(1, max_pages + 1):
        params = {"PriceTo": max_price}
        if min_price:
            params["PriceFrom"] = min_price
        if page > 1:
            params["page"] = page
        resp = requests.get(SEARCH_URL, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        items = BeautifulSoup(resp.text, "lxml").select(".c-ad-list__item")

        new_on_page = 0
        for item in items:
            link_el = item.select_one("a.c-ad-list__item-name")
            if not link_el or not link_el.get("href"):
                continue
            href = link_el["href"]
            id_match = _ID_RE.search(href)
            if not id_match or id_match.group(1) in seen_ids:
                continue
            seen_ids.add(id_match.group(1))
            new_on_page += 1
            if "poptavka" in href:
                continue

            title = link_el.get_text(" ", strip=True)
            loc_el = item.select_one(".c-ad-list__item-location")
            region = loc_el.get_text(" ", strip=True) if loc_el else ""
            if _is_foreign(f"{title} {region}"):
                continue

            price_el = item.select_one(".c-ad-list__item-price")
            digits = re.sub(r"[^\d]", "", price_el.get_text() if price_el else "")
            price = int(digits) if digits else None
            if price is None or price < max(min_price, 50_000) or price > max_price:
                continue

            disp_match = _DISPOZICE_RE.search(title)
            listings.append(
                {
                    "source": "hyperinzerce",
                    "id": id_match.group(1),
                    "title": title,
                    "price": price,
                    "address": region or "neuvedené",
                    "dispozice": disp_match.group(1).replace(" ", "") if disp_match else "neuvedené",
                    "surface_m2": _parse_surface(title),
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
    el = BeautifulSoup(resp.text, "lxml").select_one(".c-ad-detail__description")
    return el.get_text(" ", strip=True).removeprefix("Popis").strip() if el else ""

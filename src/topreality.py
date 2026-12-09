import re
import time

import requests
from bs4 import BeautifulSoup

from . import dispozice as dispozice_mod
from .foreign import is_foreign_sk

BASE_URL = "https://www.topreality.sk"
# kódy typov bytov z vyhľadávacieho formulára: garsónka, dvojgarsónka, 1-5+ izbový,
# mezonet, iný byt, loft (apartmán 110 vynechaný - väčšinou rekreačné)
FLAT_TYPES = ["101", "108", "102", "103", "104", "105", "106", "109", "107", "113"]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_ID_RE = re.compile(r"-r(\d+)\.html")


def _text(el) -> str:
    return el.get_text(" ", strip=True) if el else ""


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 40, delay: float = 1.0):
    listings = []
    seen_ids = set()
    for page in range(1, max_pages + 1):
        params = [("form", "1"), ("searchType", "string"), ("n_search", "search"), ("cena_do", str(max_price))]
        if min_price:
            params.append(("cena_od", str(min_price)))
        params += [("type[]", t) for t in FLAT_TYPES]
        path = "/vyhladavanie-nehnutelnosti.html" if page == 1 else f"/vyhladavanie-nehnutelnosti-{page}.html"
        resp = requests.get(BASE_URL + path, params=params, headers=HEADERS, timeout=30)
        resp.raise_for_status()

        new_on_page = 0
        for card in BeautifulSoup(resp.text, "lxml").select("div.item-col"):
            link = card.select_one("h2.card-title a")
            id_match = _ID_RE.search(link["href"]) if link and link.get("href") else None
            if not id_match or id_match.group(1) in seen_ids:
                continue
            seen_ids.add(id_match.group(1))
            new_on_page += 1

            digits = re.sub(r"[^\d]", "", _text(card.select_one("strong.price")))
            price = int(digits) if digits else None
            if price is None or price < min_price or price > max_price:
                continue

            street = _text(card.select_one(".location-address")).rstrip(",")
            city = _text(card.select_one(".location-city"))
            district = _text(card.select_one(".location-district")).strip("()")
            address = ", ".join(p for p in (street, city, f"okres {district}" if district else "") if p)
            area_digits = re.match(r"\d+", _text(card.select_one(".area-floor .value")))
            category = _text(card.select_one("ul.para-text li:nth-of-type(2)")) or _text(card.select_one("ul.para-text a"))
            title = _text(link)
            if is_foreign_sk(f"{title} {address}"):
                continue

            listings.append(
                {
                    "source": "topreality",
                    "id": id_match.group(1),
                    "title": title,
                    "price": price,
                    "address": address or "neuvedené",
                    "dispozice": dispozice_mod.detect(category, title),
                    "surface_m2": int(area_digits.group(0)) if area_digits else None,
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
    return _text(BeautifulSoup(resp.text, "lxml").select_one("div.description"))

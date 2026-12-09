"""Byt.sk - free real-estate classifieds (agencies and private sellers)."""
import re
import time

import requests
from bs4 import BeautifulSoup

from . import dispozice as dispozice_mod
from .foreign import is_foreign_sk

BASE_URL = "https://www.byt.sk"
SEARCH_PATH = "/vyhladavanie-nehnutelnosti.html"
FLAT_TYPES = [str(x) for x in range(101, 116)]  # garsónky až 5-izbové byty (kódy z formulára)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

_ID_RE = re.compile(r"-i(\d{5,})\.html")
_AREA_RE = re.compile(r"Plocha:\s*([\d.,]+)\s*m")


def _text(el) -> str:
    return el.get_text(" ", strip=True) if el else ""


def fetch_listings(max_price: int, min_price: int = 0, max_pages: int = 20, delay: float = 1.0):
    listings = []
    seen_ids = set()
    for page in range(1, max_pages + 1):
        params = [("Vyhladavanie[typ]", "1"), ("Vyhladavanie[cena_do]", str(max_price))]
        if min_price:
            params.append(("Vyhladavanie[cena_od]", str(min_price)))
        params += [("Vyhladavanie[druh][]", t) for t in FLAT_TYPES]
        if page > 1:
            params.append(("page", str(page)))
        resp = requests.get(BASE_URL + SEARCH_PATH, params=params, headers=HEADERS, timeout=30)
        resp.raise_for_status()

        new_on_page = 0
        for card in BeautifulSoup(resp.text, "lxml").select("div.item.list-group-item"):
            link = next((a for a in card.select("a[href]") if _ID_RE.search(a["href"])), None)
            if not link:
                continue
            listing_id = _ID_RE.search(link["href"]).group(1)
            if listing_id in seen_ids:
                continue
            seen_ids.add(listing_id)
            new_on_page += 1

            digits = re.sub(r"[^\d]", "", _text(card.select_one("h4.cena")))
            price = int(digits) if digits else None
            if price is None or price < min_price or price > max_price:
                continue
            title = _text(card.select_one("h2"))
            paragraphs = [_text(p) for p in card.select("p.text-truncate")]
            location = next((p for p in paragraphs if "kraj" in p or "okres" in p), paragraphs[0] if paragraphs else "")
            if "[SK]" not in location or is_foreign_sk(title):
                continue
            location = location.replace("[SK]", "").strip().rstrip(",")
            category = next((p for p in paragraphs if "na predaj" in p.lower()), "")
            area = _AREA_RE.search(_text(card))
            href = link["href"] if link["href"].startswith("http") else BASE_URL + link["href"]

            listings.append(
                {
                    "source": "byt_sk",
                    "id": listing_id,
                    "title": title,
                    "price": price,
                    "address": location or "neuvedené",
                    "dispozice": dispozice_mod.detect(category, title),
                    "surface_m2": round(float(area.group(1).replace(",", "."))) if area else None,
                    "url": href,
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
    # popis je priamy text v jednom z panelov (nie vo vnorených prvkoch)
    best = ""
    for el in BeautifulSoup(resp.text, "lxml").select("div.panel-body"):
        own = " ".join(t.strip() for t in el.find_all(string=True, recursive=False)).strip()
        if len(own) > len(best):
            best = own
    return best

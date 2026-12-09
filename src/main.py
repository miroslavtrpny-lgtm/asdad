import csv
import html
import io
import os
import sys
import time

import requests

from . import (bazar_sk, bazos, bazos_sk, bezrealitky, byt_sk, condition, dispozice, hyperinzerce, inzercia_sk, market,
               market_sk, nehnutelnosti,
               ownership, reality_idnes, realitymix, reas, sreality, state as state_mod, tenant, topreality)

# Rovnaký bot beží pre Česko aj Slovensko (env COUNTRY), každý s vlastnou
# Telegram skupinou, vlastnými zdrojmi a vlastnou pamäťou videných inzerátov.
COUNTRIES = {
    "cz": {
        "sources": {"bazos": bazos, "sreality": sreality, "bezrealitky": bezrealitky,
                    "reality_idnes": reality_idnes, "realitymix": realitymix, "reas": reas,
                    "hyperinzerce": hyperinzerce},
        "labels": {"bazos": "Bazoš.cz", "sreality": "Sreality.cz", "bezrealitky": "Bezrealitky.cz",
                   "reality_idnes": "Reality.iDNES.cz", "realitymix": "Realitymix.cz", "reas": "Reas.cz",
                   "hyperinzerce": "Hyperinzerce.cz"},
        "state_file": "seen.json",
        "currency": "Kč",
        "price_env": ("MIN_PRICE_CZK", "MAX_PRICE_CZK"),
        "default_range": (600_000, 1_000_000),
        "market": market,
        "all_command": "vsechno",
        "city_examples": "/krupka, /most, /praha, /usti_nad_labem",
    },
    "sk": {
        "sources": {"bazos_sk": bazos_sk, "nehnutelnosti": nehnutelnosti, "topreality": topreality,
                    "byt_sk": byt_sk, "inzercia_sk": inzercia_sk, "bazar_sk": bazar_sk},
        "labels": {"bazos_sk": "Bazoš.sk", "nehnutelnosti": "Nehnuteľnosti.sk", "topreality": "TopReality.sk",
                   "byt_sk": "Byt.sk", "inzercia_sk": "Inzercia.sk", "bazar_sk": "Bazar.sk"},
        "state_file": "seen_sk.json",
        "currency": "€",
        "price_env": ("MIN_PRICE_EUR", "MAX_PRICE_EUR"),
        "default_range": (24_500, 60_000),  # 600 000 Kč podľa kurzu ECB z 8. 12. 2026 (24,485 Kč/€)
        "market": market_sk,
        "all_command": "vsetko",
        "show_czk": True,  # kolega je Čech - pri eurách vždy aj prepočet na koruny
        "city_examples": "/kosice, /levice, /banska_bystrica, /ziar_nad_hronom",
    },
}
CFG = COUNTRIES["cz"]
SOURCES = dict(CFG["sources"])
SOURCE_LABELS = dict(CFG["labels"])
NABIDKA_CHUNK_LIMIT = 3500


def _configure(country: str) -> None:
    global CFG
    CFG = COUNTRIES[country]
    SOURCES.clear()
    SOURCES.update(CFG["sources"])
    SOURCE_LABELS.clear()
    SOURCE_LABELS.update(CFG["labels"])


def _fmt_kc(amount: int) -> str:
    return f"{amount:,}".replace(",", " ")


FALLBACK_CZK_PER_EUR = 24.485  # ECB 8. 12. 2026, keď kurz nejde načítať
CZK_PER_EUR = None


def _load_czk_rate() -> float:
    try:
        resp = requests.get("https://data-api.ecb.europa.eu/service/data/EXR/D.CZK.EUR.SP00.A",
                            params={"lastNObservations": 1, "format": "csvdata"}, timeout=15)
        resp.raise_for_status()
        row = list(csv.DictReader(io.StringIO(resp.text)))[-1]
        return float(row["OBS_VALUE"])
    except Exception as exc:  # noqa: BLE001 - kurz je len doplnok, nesmie zhodiť beh
        print(f"  varovanie: kurz ECB nejde načítať ({exc}), používam {FALLBACK_CZK_PER_EUR}", file=sys.stderr)
        return FALLBACK_CZK_PER_EUR


def _czk(amount: float) -> str:
    value = amount * CZK_PER_EUR
    step = 1000 if value >= 100_000 else 100 if value >= 10_000 else 10
    return _fmt_kc(int(round(value / step) * step))


def _money(amount: int, suffix: str = "") -> str:
    text = f"{_fmt_kc(amount)} {CFG['currency']}{suffix}"
    if CFG.get("show_czk") and CZK_PER_EUR:
        text += f" (≈ {_czk(amount)} Kč{suffix})"
    return text


def _money_range(low: int, high: int, suffix: str = "") -> str:
    text = f"{_fmt_kc(low)}–{_fmt_kc(high)} {CFG['currency']}{suffix}"
    if CFG.get("show_czk") and CZK_PER_EUR:
        text += f" (≈ {_czk(low)}–{_czk(high)} Kč{suffix})"
    return text


def _format_market_line(market_estimate) -> str:
    if not market_estimate:
        return "📊 Odhad hodnoty: neuvedené (nedostatok porovnateľných bytov v okolí)"
    parts = [f"medián okolia {_money(market_estimate['median_price_per_m2'], '/m²')}"]
    if market_estimate["estimated_value"]:
        parts.append(f"odhad ~{_money(market_estimate['estimated_value'])}")
    parts.append(f"z {market_estimate['comps_count']} porovnateľných")
    return f"📊 Odhad hodnoty: {market_estimate['verdict']} ({', '.join(parts)})"


def _format_rent_line(rent_estimate) -> str:
    if not rent_estimate:
        return "🏦 Odhad nájmu: neuvedené (nedostatok porovnateľných bytov v okolí)"
    if "value" in rent_estimate:
        return f"🏦 Nájom: {_money(rent_estimate['value'], '/mesiac')} ({rent_estimate['source']})"
    return (
        f"🏦 Odhad nájmu: {_money_range(rent_estimate['low'], rent_estimate['high'], '/mesiac')} "
        f"({rent_estimate['source']}, z {rent_estimate['comps_count']} porovnateľných)"
    )


def _format_price_range(min_price: int, max_price: int) -> str:
    return f"od {_money_range(min_price, max_price)}".replace("–", " do ", 1) if min_price else f"do {_money(max_price)}"


def _format_message(listing: dict, min_price: int, max_price: int) -> str:
    price_fmt = _money(listing["price"])
    range_fmt = _format_price_range(min_price, max_price)
    return (
        f"🏠 <b>Nový byt {range_fmt}</b> ({SOURCE_LABELS[listing['source']]})\n"
        f"{html.escape(listing['title'])}\n\n"
        f"📍 Adresa: {html.escape(listing['address'])}\n"
        f"📐 Dispozícia: {html.escape(listing['dispozice'])}\n"
        f"💰 Cena: {price_fmt}\n"
        f"🏷 Vlastníctvo: {html.escape(listing.get('ownership', 'neuvedené'))}\n"
        f"🧑‍🤝‍🧑 Nájomník: {html.escape(listing['tenant'])}\n"
        f"🔧 Stav: {html.escape(listing['condition'])}\n"
        f"{html.escape(_format_market_line(listing.get('market_estimate')))}\n"
        f"{html.escape(_format_rent_line(listing.get('rent_estimate')))}\n\n"
        f"🔗 {listing['url']}\n\n"
        f"<i>Odhad hodnoty aj nájmu je len orientačný, počítaný z aktuálnych ponúk v okolí (nie skutočná trhová hodnota z katastra).</i>"
    )


def _resolve_description(listing: dict) -> str:
    try:
        module = SOURCES[listing["source"]]
        full = module.fetch_full_description(listing["url"])
        return full or listing.get("description", "")
    except Exception as exc:  # noqa: BLE001 - best effort, never let this break the run
        print(f"  varovanie: nepodarilo sa načítať detail {listing['url']}: {exc}", file=sys.stderr)
        return listing.get("description", "")


def _help_text() -> str:
    first_city = CFG["city_examples"].split(",")[0]
    return (
        "🤖 <b>Príkazy</b>\n"
        f"/{CFG['all_command']} – všetky aktuálne byty v našom cenovom rozsahu\n"
        f"{first_city} – byty v danom meste (funguje pre každé mesto, napr. {CFG['city_examples']})\n"
        "Názov mesta píš bez diakritiky, viacslovný s podčiarkovníkom."
    )


_HELP_COMMANDS = {"start", "help", "pomoc"}
_ALL_COMMANDS = {"vsechno", "vsetko", "nabidka"}


def _fingerprint(listing: dict):
    return (listing["price"], dispozice.rooms(listing.get("dispozice")), listing.get("surface_m2"))


def _same_flat(a, b) -> bool:
    """Ten istý byt inzerovaný na viacerých portáloch: rovnaká cena a počet izieb,
    plocha do 3 m² (ak ju poznajú oba inzeráty). Bez známeho počtu izieb nespájame."""
    if a[0] != b[0] or a[1] is None or a[1] != b[1]:
        return False
    return abs(a[2] - b[2]) <= 3 if a[2] and b[2] else True


def _group_duplicates(listings: list) -> list:
    groups = []  # [(representative listing, [source labels])]
    for listing in sorted(listings, key=lambda l: l["price"]):
        fp = _fingerprint(listing)
        group = next((g for g in groups if _same_flat(_fingerprint(g[0]), fp)), None)
        label = SOURCE_LABELS[listing["source"]]
        if group:
            if label not in group[1]:
                group[1].append(label)
        else:
            groups.append((listing, [label]))
    return groups


def _send_listing_list(telegram, token: str, chat_id: str, listings: list, title: str) -> None:
    groups = _group_duplicates(listings)
    header = f"📋 <b>{html.escape(title)}</b> ({len(groups)} bytov):\n\n"
    lines = [
        f"{i}. {_money(l['price'])} | {html.escape(l['dispozice'])} | "
        f"{html.escape(l['address'])} | {' + '.join(labels)}\n{l['url']}"
        for i, (l, labels) in enumerate(groups, 1)
    ]
    chunk = header
    for line in lines:
        candidate = f"{chunk}{line}\n\n"
        if len(candidate) > NABIDKA_CHUNK_LIMIT and chunk != header:
            telegram.send_message(token, chat_id, chunk.rstrip())
            time.sleep(1)
            chunk = f"{line}\n\n"
        else:
            chunk = candidate
    telegram.send_message(token, chat_id, chunk.rstrip())


def _city_query(text: str) -> str:
    """'/usti_nad_labem', '/Ústí nad Labem' aj '/krupka@MojBot' -> slug 'usti-nad-labem' / 'krupka'."""
    first, _, rest = text[1:].partition(" ")
    first = first.split("@")[0]
    return market._slugify(f"{first} {rest}".replace("_", " "))


def _in_city(listing: dict, city_slug: str) -> bool:
    # Bazoš uvádza len okresné mesto, skutočná obec býva v nadpise alebo popise
    haystack = " ".join(listing.get(k) or "" for k in ("address", "title", "description"))
    return f"-{city_slug}-" in f"-{market._slugify(haystack)}-"


def _handle_commands(telegram, token: str, chat_id: str, last_update_id: int, all_listings: list, min_price: int, max_price: int) -> int:
    try:
        updates = telegram.get_updates(token, offset=last_update_id + 1)
    except Exception as exc:  # noqa: BLE001 - never let a Telegram hiccup break the scan
        print(f"  chyba pri čítaní Telegram príkazov: {exc}", file=sys.stderr)
        return last_update_id

    range_fmt = _format_price_range(min_price, max_price)
    new_last_update_id = last_update_id
    for update in updates:
        new_last_update_id = max(new_last_update_id, update.get("update_id", new_last_update_id))
        message = update.get("message") or {}
        text = (message.get("text") or "").strip()
        if not text.startswith("/"):
            continue
        msg_chat_id = str(message.get("chat", {}).get("id", ""))
        if msg_chat_id != str(chat_id):
            continue  # ignoruj príkazy z iných chatov, nie je to náš nakonfigurovaný chat

        query = _city_query(text)
        print(f"  prijatý príkaz {text!r}")
        try:
            if not query or query in _HELP_COMMANDS:
                telegram.send_message(token, chat_id, _help_text())
            elif query in _ALL_COMMANDS:
                if all_listings:
                    _send_listing_list(telegram, token, chat_id, all_listings, f"Aktuálne byty {range_fmt}")
                else:
                    telegram.send_message(token, chat_id, f"Aktuálne nie je v ponuke žiadny byt {range_fmt}.")
            else:
                found = [l for l in all_listings if _in_city(l, query)]
                if found:
                    _send_listing_list(telegram, token, chat_id, found, f"Byty – {query.replace('-', ' ')}, {range_fmt}")
                else:
                    telegram.send_message(
                        token, chat_id,
                        f"V lokalite „{html.escape(query.replace('-', ' '))}“ teraz nie je žiadny byt {range_fmt}.\n"
                        f"Skús /{CFG['all_command']} alebo iné mesto (bez diakritiky, viacslovné s podčiarkovníkom, "
                        f"napr. {CFG['city_examples'].split(', ')[-1]}).",
                    )
        except Exception as exc:  # noqa: BLE001
            print(f"  chyba pri odpovedi na {text!r}: {exc}", file=sys.stderr)

    return new_last_update_id


def main() -> None:
    global CZK_PER_EUR
    _configure((os.environ.get("COUNTRY") or "cz").lower())
    if CFG.get("show_czk"):
        CZK_PER_EUR = _load_czk_rate()
        print(f"Kurz ECB: 1 € = {CZK_PER_EUR} Kč")
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    min_env, max_env = CFG["price_env"]
    min_price = int(os.environ.get(min_env) or CFG["default_range"][0])
    max_price = int(os.environ.get(max_env) or CFG["default_range"][1])
    state_path = state_mod.DEFAULT_PATH.parent / CFG["state_file"]
    estimator = CFG["market"]

    from . import telegram  # imported here so a first (priming) run works without credentials

    source_names = tuple(SOURCES.keys())
    seen, first_run = state_mod.load_state(path=state_path, sources=source_names)
    seen_ids = {name: set(seen[name]) for name in source_names}
    last_update_id = seen.get("last_update_id", 0)
    primed = set(seen.get("primed_sources", []))
    price_range = [min_price, max_price]
    if not first_run and seen.get("price_range", price_range) != price_range:
        primed = set()  # nový cenový rozsah - staršie byty v ňom neposielať ako nové

    all_listings = []
    failed = set()
    for name, module in SOURCES.items():
        print(f"Sťahujem inzeráty z {SOURCE_LABELS[name]}...")
        try:
            listings = module.fetch_listings(max_price, min_price=min_price)
        except Exception as exc:  # noqa: BLE001 - nedostupný portál nesmie zhodiť ostatné
            print(f"  {SOURCE_LABELS[name]} je nedostupný, preskakujem: {exc}", file=sys.stderr)
            failed.add(name)
            continue
        kept = [l for l in listings if not ownership.excluded_reason(l["title"], l["url"], l.get("description", ""))]
        print(f"  nájdených {len(listings)} inzerátov od {min_price} do {max_price} {CFG['currency']}, "
              f"vyradených {len(listings) - len(kept)} (dražba, podiel, obecný byt, prevod nájmu, výmena)")
        all_listings.extend(kept)

    if token and chat_id:
        last_update_id = _handle_commands(telegram, token, chat_id, last_update_id, all_listings, min_price, max_price)

    if first_run:
        for listing in all_listings:
            seen_ids[listing["source"]].add(listing["id"])
        state_to_save = {name: sorted(ids) for name, ids in seen_ids.items()}
        state_to_save["last_update_id"] = last_update_id
        state_to_save["primed_sources"] = [n for n in source_names if n not in failed]
        state_to_save["price_range"] = price_range
        state_mod.save_state(state_to_save, path=state_path, sources=source_names)
        print(
            f"Prvý beh: {len(all_listings)} existujúcich inzerátov označených ako videných, "
            "bez odoslania na Telegram. Od ďalšieho behu prídu už len nové inzeráty."
        )
        return

    if not token or not chat_id:
        raise SystemExit(
            "Chýba TELEGRAM_BOT_TOKEN alebo TELEGRAM_CHAT_ID - nastav ich ako "
            "premenné prostredia (lokálne cez .env, na GitHub cez repo Secrets)."
        )

    for name in source_names:
        if name not in primed and name not in failed:
            current = [l for l in all_listings if l["source"] == name]
            seen_ids[name].update(l["id"] for l in current)
            primed.add(name)
            print(f"Nový zdroj {SOURCE_LABELS[name]}: {len(current)} existujúcich inzerátov označených ako videných (bez odoslania).")

    # byty, o ktorých už vieme (z ľubovoľného portálu) - nový inzerát toho istého bytu
    # na ďalšom portáli neposielame znova
    known = [_fingerprint(l) for l in all_listings if l["id"] in seen_ids[l["source"]]]
    new_count = 0
    for listing in all_listings:
        source, listing_id = listing["source"], listing["id"]
        if listing_id in seen_ids[source]:
            continue
        seen_ids[source].add(listing_id)
        fp = _fingerprint(listing)
        if any(_same_flat(k, fp) for k in known):
            print(f"  duplicita (ten istý byt už poznáme z iného inzerátu): {listing['url']}")
            continue
        known.append(fp)

        full_description = _resolve_description(listing)
        reason = ownership.excluded_reason(listing["title"], listing["url"], full_description)
        if reason:
            print(f"  vyradený ({reason}): {listing['url']}")
            continue
        listing["ownership"] = ownership.detect(f"{listing['title']} {full_description}")
        listing["tenant"] = tenant.detect_tenant(full_description)
        listing["condition"] = condition.detect_condition(full_description)

        try:
            listing["market_estimate"] = estimator.estimate_value(listing)
        except Exception as exc:  # noqa: BLE001 - odhad je len bonus, nesmie zhodiť beh
            print(f"  varovanie: odhad hodnoty zlyhal ({listing['url']}): {exc}", file=sys.stderr)
            listing["market_estimate"] = None
        try:
            listing["rent_estimate"] = estimator.estimate_rent(listing, full_description)
        except Exception as exc:  # noqa: BLE001
            print(f"  varovanie: odhad nájmu zlyhal ({listing['url']}): {exc}", file=sys.stderr)
            listing["rent_estimate"] = None

        message = _format_message(listing, min_price, max_price)
        try:
            telegram.send_message(token, chat_id, message)
            new_count += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  chyba pri odosielaní na Telegram ({listing['url']}): {exc}", file=sys.stderr)
        time.sleep(1)

    state_to_save = {name: sorted(ids) for name, ids in seen_ids.items()}
    state_to_save["last_update_id"] = last_update_id
    state_to_save["primed_sources"] = sorted(primed)
    state_to_save["price_range"] = price_range
    state_mod.save_state(state_to_save, path=state_path, sources=source_names)
    print(f"Hotovo. Nových inzerátov odoslaných na Telegram: {new_count}")


if __name__ == "__main__":
    main()

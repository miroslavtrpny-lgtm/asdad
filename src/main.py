import html
import os
import sys
import time

from . import bazos, bezrealitky, condition, hyperinzerce, market, ownership, reality_idnes, realitymix, reas, sreality, state as state_mod, tenant

SOURCES = {
    "bazos": bazos,
    "sreality": sreality,
    "bezrealitky": bezrealitky,
    "reality_idnes": reality_idnes,
    "realitymix": realitymix,
    "reas": reas,
    "hyperinzerce": hyperinzerce,
}
SOURCE_LABELS = {
    "bazos": "Bazoš.cz",
    "sreality": "Sreality.cz",
    "bezrealitky": "Bezrealitky.cz",
    "reality_idnes": "Reality.iDNES.cz",
    "realitymix": "Realitymix.cz",
    "reas": "Reas.cz",
    "hyperinzerce": "Hyperinzerce.cz",
}
NABIDKA_CHUNK_LIMIT = 3500


def _fmt_kc(amount: int) -> str:
    return f"{amount:,}".replace(",", " ")


def _format_market_line(market_estimate) -> str:
    if not market_estimate:
        return "📊 Odhad hodnoty: neuvedené (nedostatok porovnateľných bytov v okolí)"
    parts = [f"medián okolia {_fmt_kc(market_estimate['median_price_per_m2'])} Kč/m²"]
    if market_estimate["estimated_value"]:
        parts.append(f"odhad ~{_fmt_kc(market_estimate['estimated_value'])} Kč")
    parts.append(f"z {market_estimate['comps_count']} porovnateľných")
    return f"📊 Odhad hodnoty: {market_estimate['verdict']} ({', '.join(parts)})"


def _format_rent_line(rent_estimate) -> str:
    if not rent_estimate:
        return "🏦 Odhad nájmu: neuvedené (nedostatok porovnateľných bytov v okolí)"
    if "value" in rent_estimate:
        return f"🏦 Nájom: {_fmt_kc(rent_estimate['value'])} Kč/mesiac ({rent_estimate['source']})"
    return (
        f"🏦 Odhad nájmu: {_fmt_kc(rent_estimate['low'])}–{_fmt_kc(rent_estimate['high'])} Kč/mesiac "
        f"({rent_estimate['source']}, z {rent_estimate['comps_count']} porovnateľných)"
    )


def _format_price_range(min_price: int, max_price: int) -> str:
    return f"od {_fmt_kc(min_price)} do {_fmt_kc(max_price)} Kč" if min_price else f"do {_fmt_kc(max_price)} Kč"


def _format_message(listing: dict, min_price: int, max_price: int) -> str:
    price_fmt = _fmt_kc(listing["price"])
    range_fmt = _format_price_range(min_price, max_price)
    return (
        f"🏠 <b>Nový byt {range_fmt}</b> ({SOURCE_LABELS[listing['source']]})\n"
        f"{html.escape(listing['title'])}\n\n"
        f"📍 Adresa: {html.escape(listing['address'])}\n"
        f"📐 Dispozícia: {html.escape(listing['dispozice'])}\n"
        f"💰 Cena: {price_fmt} Kč\n"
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


HELP_TEXT = (
    "🤖 <b>Príkazy</b>\n"
    "/vsechno – všetky aktuálne byty v našom cenovom rozsahu\n"
    "/krupka – byty v danom meste (funguje pre každé mesto, napr. /most, /praha, /usti_nad_labem)\n"
    "Názov mesta píš bez diakritiky, viacslovný s podčiarkovníkom."
)
_HELP_COMMANDS = {"start", "help", "pomoc"}
_ALL_COMMANDS = {"vsechno", "nabidka"}


def _send_listing_list(telegram, token: str, chat_id: str, listings: list, title: str) -> None:
    ordered = sorted(listings, key=lambda l: l["price"])
    header = f"📋 <b>{html.escape(title)}</b> ({len(ordered)} inzerátov):\n\n"
    lines = [
        f"{i}. {_fmt_kc(l['price'])} Kč | {html.escape(l['dispozice'])} | "
        f"{html.escape(l['address'])} | {SOURCE_LABELS[l['source']]}\n{l['url']}"
        for i, l in enumerate(ordered, 1)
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
                telegram.send_message(token, chat_id, HELP_TEXT)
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
                        "Skús /vsechno alebo iné mesto (bez diakritiky, viacslovné s podčiarkovníkom, napr. /usti_nad_labem).",
                    )
        except Exception as exc:  # noqa: BLE001
            print(f"  chyba pri odpovedi na {text!r}: {exc}", file=sys.stderr)

    return new_last_update_id


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    max_price = int(os.environ.get("MAX_PRICE_CZK") or "1000000")
    min_price = int(os.environ.get("MIN_PRICE_CZK") or "600000")

    from . import telegram  # imported here so a first (priming) run works without credentials

    source_names = tuple(SOURCES.keys())
    seen, first_run = state_mod.load_state(sources=source_names)
    seen_ids = {name: set(seen[name]) for name in source_names}
    last_update_id = seen.get("last_update_id", 0)
    primed = set(seen.get("primed_sources", []))
    price_range = [min_price, max_price]
    if not first_run and seen.get("price_range", price_range) != price_range:
        primed = set()  # nový cenový rozsah - staršie byty v ňom neposielať ako nové

    all_listings = []
    for name, module in SOURCES.items():
        print(f"Sťahujem inzeráty z {SOURCE_LABELS[name]}...")
        listings = module.fetch_listings(max_price, min_price=min_price)
        kept = [l for l in listings if not ownership.excluded_reason(l["title"], l["url"], l.get("description", ""))]
        print(f"  nájdených {len(listings)} inzerátov od {min_price} do {max_price} Kč, "
              f"vyradených {len(listings) - len(kept)} (dražba, podiel, obecný byt, prevod nájmu, výmena)")
        all_listings.extend(kept)

    if token and chat_id:
        last_update_id = _handle_commands(telegram, token, chat_id, last_update_id, all_listings, min_price, max_price)

    if first_run:
        for listing in all_listings:
            seen_ids[listing["source"]].add(listing["id"])
        state_to_save = {name: sorted(ids) for name, ids in seen_ids.items()}
        state_to_save["last_update_id"] = last_update_id
        state_to_save["primed_sources"] = list(source_names)
        state_to_save["price_range"] = price_range
        state_mod.save_state(state_to_save, sources=source_names)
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
        if name not in primed:
            current = [l for l in all_listings if l["source"] == name]
            seen_ids[name].update(l["id"] for l in current)
            primed.add(name)
            print(f"Nový zdroj {SOURCE_LABELS[name]}: {len(current)} existujúcich inzerátov označených ako videných (bez odoslania).")

    new_count = 0
    for listing in all_listings:
        source, listing_id = listing["source"], listing["id"]
        if listing_id in seen_ids[source]:
            continue
        seen_ids[source].add(listing_id)

        full_description = _resolve_description(listing)
        reason = ownership.excluded_reason(listing["title"], listing["url"], full_description)
        if reason:
            print(f"  vyradený ({reason}): {listing['url']}")
            continue
        listing["ownership"] = ownership.detect(f"{listing['title']} {full_description}")
        listing["tenant"] = tenant.detect_tenant(full_description)
        listing["condition"] = condition.detect_condition(full_description)

        try:
            listing["market_estimate"] = market.estimate_value(listing)
        except Exception as exc:  # noqa: BLE001 - odhad je len bonus, nesmie zhodiť beh
            print(f"  varovanie: odhad hodnoty zlyhal ({listing['url']}): {exc}", file=sys.stderr)
            listing["market_estimate"] = None
        try:
            listing["rent_estimate"] = market.estimate_rent(listing, full_description)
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
    state_mod.save_state(state_to_save, sources=source_names)
    print(f"Hotovo. Nových inzerátov odoslaných na Telegram: {new_count}")


if __name__ == "__main__":
    main()

from . import bazos

BASE_URL = "https://reality.bazos.sk"


def fetch_listings(max_price: int, min_price: int = 0, **kwargs):
    # bazos.sk ukazuje 40 inzerátov na stranu (bazos.cz 20); "Zahraničie" vyradí spoločný filter
    return bazos.fetch_listings(max_price, min_price=min_price, base_url=BASE_URL,
                                search_path="/predam/byt/", page_size=40, source="bazos_sk", **kwargs)


fetch_full_description = bazos.fetch_full_description

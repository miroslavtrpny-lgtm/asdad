import json
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "seen.json"
MAX_KEEP_PER_SOURCE = 6000
DEFAULT_SOURCES = ("bazos", "sreality", "bezrealitky", "reality_idnes", "realitymix", "reas", "hyperinzerce")
# reality_idnes zámerne chýba: po oprave stránkovania sa musí znova ticho zaučiť
LEGACY_PRIMED = ("bazos", "sreality", "bezrealitky")


def load_state(path=DEFAULT_PATH, sources=DEFAULT_SOURCES):
    """Returns (state_dict, is_first_run). state["primed_sources"] lists the
    sources whose current backlog was already marked as seen, so a newly added
    source can be primed silently instead of flooding Telegram."""
    if not path.exists():
        state = {s: [] for s in sources}
        state["last_update_id"] = 0
        state["primed_sources"] = []
        return state, True
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    for s in sources:
        state.setdefault(s, [])
    state.setdefault("last_update_id", 0)
    is_first_run = all(not state[s] for s in sources)
    if "primed_sources" not in state:
        state["primed_sources"] = [] if is_first_run else [s for s in LEGACY_PRIMED if s in sources]
    state.setdefault("price_range", [600000, 1000000])
    return state, is_first_run


def save_state(state, path=DEFAULT_PATH, sources=DEFAULT_SOURCES):
    trimmed = {s: state.get(s, [])[-MAX_KEEP_PER_SOURCE:] for s in sources}
    trimmed["last_update_id"] = state.get("last_update_id", 0)
    trimmed["primed_sources"] = sorted(state.get("primed_sources", []))
    if "price_range" in state:
        trimmed["price_range"] = state["price_range"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=2)

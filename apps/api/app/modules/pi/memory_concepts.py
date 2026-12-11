"""Small-business concepts: words that mean the same thing in an owner's memory.

Memory recall matched only shared words, so "what do they sell" never met "Sells school uniforms"
by meaning, and "vendors" never met "suppliers" (measured: paraphrase recall top-3 2/8,
docs/pi-saas/pi-eval-baselines.md). Embeddings would close more of that gap but are an owner
decision still open; this is the free, deterministic step: a closed list of general business
concepts in English and Roman Urdu. A word that shares only a concept with a record earns less
than a word the record really contains (memory_rank.CONCEPT), so exact matches always win.

The groups describe businesses in general, never one test case; the held-out recall set in
evalkit/baselines.py was written before this list and is not used to tune it.
"""

from collections.abc import Callable

# Each group is one concept. Words are written plainly; they are stemmed when the index is built,
# with the same stemmer the ranker uses, so "sells", "selling" and "sell" all meet.
GROUPS: tuple[tuple[str, ...], ...] = (
    ("sell", "sale", "product", "goods", "item", "merchandise", "offer", "bech", "bechte", "maal"),
    ("stock", "inventory", "goods", "maal", "supply", "shortage", "khatam"),
    ("run", "short", "shortage", "finish", "empty", "khatam", "out"),
    ("budget", "spend", "spending", "cost", "money", "afford", "expense", "kharcha", "paisa"),
    ("marketing", "advertising", "ads", "advert", "promotion", "campaign", "publicity"),
    ("expand", "expansion", "grow", "growth", "branch", "location", "outlet", "open"),
    ("call", "phone", "ring", "contact", "rabta"),
    ("app", "application", "software", "mobile", "system"),
    ("reject", "refuse", "decline", "turn", "inkar"),
    ("pay", "payment", "paid", "settle", "owe", "transfer", "adayigi"),
    ("supplier", "vendor", "wholesaler", "distributor"),
    ("follower", "audience", "fan", "subscriber", "reach"),
    ("instagram", "facebook", "tiktok", "youtube", "social", "media"),
    ("staff", "employee", "worker", "team", "member", "mulazim"),
    ("customer", "client", "buyer", "gahak"),
    ("delivery", "deliver", "courier", "shipping", "ship", "dispatch"),
    ("discount", "cheap", "cheaper", "rebate", "deal", "concession"),
    ("bulk", "wholesale", "quantity", "large"),
    ("invoice", "bill", "receipt"),
    ("shop", "store", "dukan", "outlet"),
    ("price", "rate", "cost", "qeemat"),
    ("time", "hour", "morning", "evening", "waqt"),
)


def build(stem: Callable[[str], str]) -> dict[str, frozenset[int]]:
    """Stemmed word -> the concept groups it belongs to."""
    index: dict[str, set[int]] = {}
    for number, group in enumerate(GROUPS):
        for word in group:
            # the stemmer leaves short plurals alone ("calls" -> "cals", "runs" stays) and cuts
            # "shortages" to "shortag": index the plural spellings too so a record's word meets
            for form in (word, word + "s", word + "es"):
                index.setdefault(stem(form), set()).add(number)
    return {word: frozenset(groups) for word, groups in index.items()}

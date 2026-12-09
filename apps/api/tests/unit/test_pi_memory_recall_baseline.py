"""Memory recall baseline: how often the lexical ranker puts the right record in the top 3.

The set is hand-written, one customer's memory and queries in five classes. The measured rates
are asserted as a floor (a regression guard), and the paraphrase class, where a query shares NO
word with its record, is expected to be weak: that number is the evidence for or against adding
semantic vectors (slice 3 of the central-intelligence plan). Raise a floor when the ranker improves.
"""

import pytest

from app.modules.pi import memory_rank

RECORDS = [
    ("r1", "Sells school uniforms from a shop in Okara", "facts"),
    ("r2", "Monthly budget for marketing is around 50000 rupees", "facts"),
    ("r3", "Stock of white shirts runs out every Thursday", "problems"),
    ("r4", "Wants invoices sent in Urdu", "facts"),
    ("r5", "Two staff members work at the counter", "facts"),
    ("r6", "Delivery to Lahore takes three days by courier", "facts"),
    ("r7", "Prefers calls after 6 pm because mornings are busy", "facts"),
    ("r8", "Rejected the idea of a mobile app", "rejections"),
    ("r9", "Customers keep asking for discounts on bulk orders", "problems"),
    ("r10", "Opening a second branch in Faisalabad next spring", "facts"),
    ("r11", "Pays suppliers by bank transfer every Monday", "facts"),
    ("r12", "Instagram page has about 2000 followers", "facts"),
]
# (class, query, expected record id)
CASES = [
    ("exact", "how many staff at the counter", "r5"),
    ("exact", "what is the marketing budget", "r2"),
    ("exact", "when does white shirts stock run out", "r3"),
    ("exact", "invoices in Urdu", "r4"),
    ("exact", "second branch Faisalabad", "r10"),
    ("variant", "who delivers orders to lahore courier", "r6"),
    ("variant", "supplier payments", "r11"),
    ("variant", "discount on bulk order", "r9"),
    ("variant", "follower count on instagram", "r12"),
    ("roman", "dukaan kahan hai Okara uniform", "r1"),
    ("roman", "budget kitna hai marketing ka", "r2"),
    ("roman", "kab call karun after 6", "r7"),
    ("paraphrase", "what do they sell", "r1"),
    ("paraphrase", "how much can they spend on ads", "r2"),
    ("paraphrase", "which day do they run short of goods", "r3"),
    ("paraphrase", "are they expanding", "r10"),
    ("paraphrase", "best time to phone them", "r7"),
    ("paraphrase", "did they turn down building software for phones", "r8"),
    ("paraphrase", "how do they settle what they owe vendors", "r11"),
    ("paraphrase", "how big is their social media audience", "r12"),
]


def _rank(query):
    rows = [
        {"text": text, "source": source, "status": "owner_said", "id": rid}
        for rid, text, source in RECORDS
    ]
    return [r["id"] for r in memory_rank.order(rows, query)]


def rates(cls):
    hits1 = hits3 = total = 0
    for kind, query, want in CASES:
        if kind != cls:
            continue
        got = _rank(query)
        total += 1
        hits1 += got[:1] == [want]
        hits3 += want in got[:3]
    return hits1, hits3, total


@pytest.mark.parametrize(
    ("cls", "floor3"),
    [("exact", 5), ("variant", 4), ("roman", 3), ("paraphrase", 2)],
)
def test_recall_in_the_top_three_does_not_fall(cls, floor3):
    _, hits3, _ = rates(cls)
    assert hits3 >= floor3


def test_print_the_baseline(capsys):
    with capsys.disabled():
        for cls in ("exact", "variant", "roman", "paraphrase"):
            h1, h3, n = rates(cls)
            print(f"\nBASELINE {cls}: top1 {h1}/{n}  top3 {h3}/{n}", end="")
        print()

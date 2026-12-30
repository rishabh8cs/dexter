import numpy as np
from dexter.cache import LIMIT, key
from dexter.rag import emb

SAME = [   # should match
    ("Show all refunds", "list every refund"), ("Show refund rows", "Show refund transactions"),
    ("Flag transactions above 10,000", "Flag transactions over 10000"),
    ("Flag transactions above 10000", "flag transactions exceeding 10k"),
    ("Show all refunds for Zephyra", "Show Zephyra refunds"), ("Show refunds in euros", "Show refunds in EUR"),
    ("Show all transactions for Quillmark Devices", "list Quillmark transactions"),
    ("Show the spend for each account", "Show spend per account"),
    ("Show spend by client", "Show spend for every company"),
    ("Find rows with a missing country", "Which rows have a missing country?"),
    ("Show refunds in the US", "Show refunds in the United States"),
    ("Show foreign transactions", "please show me foreign transactions"),
]
DIFFERENT = [   # must never match
    ("Flag transactions above 10000", "Flag transactions above 1000"),
    ("Flag transactions above 10000", "Flag transactions below 10000"),
    ("Show refunds for Zephyra", "Show refunds for Tarnwood"), ("List pending transactions", "List posted transactions"),
    ("Show refunds in euros", "Show refunds in dollars"), ("Show US refunds", "Show us refunds"),
    ("Show rows with a country", "Show rows without a country"),
    ("Show transactions in USD but not EUR", "Show transactions in EUR but not USD"),
    ("Show travel purchases", "Show hotel purchases"), ("Show spend per client", "Show spend per account"),
    ("Show the top 3 merchants", "Show the top 5 merchants"), ("Show refunds this week", "Show refunds this week"),
]

def matches(pairs):
    count = 0
    for a, b in pairs:
        va, vb = np.array(emb.embed_documents([a, b]))
        score = va @ vb / (np.linalg.norm(va) * np.linalg.norm(vb))
        words = key(a) == key(b) != ""
        count += bool(words and score >= LIMIT)
        print(f"{score:.3f}", "same words " if words else "other words", a, "|", b)
    return count

good, wrong = matches(SAME), matches(DIFFERENT)
print(f"limit {LIMIT}: {good} of {len(SAME)} good matches, {wrong} wrong matches")

import json, os, re
from dexter.rag import connect, emb

LIMIT = float(os.getenv("CACHE_LIMIT", "0.85"))
CAN_SAVE = os.getenv("CACHE_SAVE") == "1"

SKIP = set("a an the of for in on me please show list find get give display is are was were which what that than".split())
SAME = {"company": "client", "row": "transaction", "euro": "eur", "€": "eur", "dollar": "usd", "$": "usd",
        "pound": "gbp", "£": "gbp", "rupee": "inr", "₹": "inr", "each": "per", "every": "per", "by": "per",
        "over": "above", "exceed": "above", "exceeding": "above", "more": "above", "greater": "above", ">": "above",
        "under": "below", "<": "below", "no": "not", "non": "not", "without": "not",
        "except": "not", "exclude": "not", "excluding": "not", "have": "with", "has": "with", "having": "with"}
DATES = set("today yesterday tomorrow now last this past current latest recent ago day week month year "
            "monday tuesday wednesday thursday friday saturday sunday".split())

def key(text: str) -> str:
    """The words that matter, in order. Two requests can match only if their keys are equal."""
    t = re.sub(r"\bUS\b|\bU\.S\.|(?i:\bunited states\b)", "usa", text)       # US the country, not "show us"
    t = re.sub(r"\bIN\b", "india", t).lower().replace("’", "'").replace("n't", " not")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)                                # 10,000 -> 10000
    t = re.sub(r"\b(\d+)\s?k\b", r"\g<1>000", t)                             # 10k -> 10000
    t = re.sub(r"\b(quillmark) devices\b|\b(tarnwood) systems\b", r"\1\2", t)
    t = re.sub(r"\b(show|list|find|get|give)( me)? (all|every|each)\b", "", t)       # "list every refund" -> "refund"
    t = re.sub(r"^(.*) (?:for|from) (zephyra|quillmark|tarnwood)\W*$", r"\2 \1", t)  # "refunds for X" -> "X refunds"
    words = []
    for w in re.findall(r"(?<!\w)-?\d+(?:\.\d+)?\b|\w+|[^\w\s.,;:?!'\"()-]", t):
        if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "is", "us")):
            w = w[:-3] + "y" if w.endswith("ies") else w[:-1]                # refunds -> refund
        w = SAME.get(w, w)
        if w not in SKIP:
            words.append(w)
    return "" if DATES & set(words) else " ".join(words)                     # "last week" changes, so never reuse it

def clear(db):
    """ingest() calls this, because new specs can make old rules wrong."""
    db.execute("CREATE TABLE IF NOT EXISTS rule_cache "
               "(request text PRIMARY KEY, cache_key text, rule jsonb, embedding vector(768))")
    db.execute("DELETE FROM rule_cache")

def lookup(request: str) -> dict | None:
    if not key(request):
        return None
    v = str(emb.embed_query(request))
    with connect() as db:
        row = db.execute("SELECT request, rule, 1 - (embedding <=> %s::vector) FROM rule_cache WHERE cache_key = %s "
                         "ORDER BY embedding <=> %s::vector LIMIT 1", (v, key(request), v)).fetchone()
    return {"request": row[0], "rule": row[1]} if row and row[2] >= LIMIT else None

def save(request: str, rule: dict, specs: list[dict]):
    if not key(request):
        return
    v, bodies = str(emb.embed_query(request)), [h["body"] for h in specs]
    rule = {k: x for k, x in rule.items() if k != "id"}     # each reuse gets a new id for approval
    with connect() as db, db.transaction():
        found = db.execute("SELECT count(*) FROM docs WHERE body = ANY(%s)", (bodies,)).fetchone()[0]
        if found < len(bodies):
            return                              # the specs changed after this rule was written
        db.execute("INSERT INTO rule_cache VALUES (%s, %s, %s::jsonb, %s::vector) ON CONFLICT (request) DO UPDATE "
                   "SET cache_key = EXCLUDED.cache_key, rule = EXCLUDED.rule, embedding = EXCLUDED.embedding",
                   (request, key(request), json.dumps(rule), v))

def forget(request: str):
    with connect() as db:
        db.execute("DELETE FROM rule_cache WHERE request = %s", (request,))

import os, re, sys
from pathlib import Path
import psycopg
from langchain_openai import OpenAIEmbeddings

# Ollama and Cloudflare both speak the OpenAI format, so only the settings change between them.
emb = OpenAIEmbeddings(model=os.environ["EMBED_MODEL"], base_url=os.environ["EMBED_URL"],
                       api_key=os.environ["EMBED_KEY"], check_embedding_ctx_length=False, model_kwargs={"encoding_format": "float"})

def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)

def chunks():
    """One chunk per '## ' heading, so each chunk is about one topic."""
    for f in sorted(Path("data/specs").glob("*.md")):
        for part in re.split(r"(?m)^## ", f.read_text()):
            if part.strip():
                yield part.splitlines()[0].strip(), part.strip()

def ingest():
    from dexter.cache import clear      # here, not at the top, because cache.py imports this file
    docs = list(chunks())
    if not docs:
        sys.exit("No specs found. Run this from ~/dexter.")
    vectors = emb.embed_documents([body for _, body in docs])
    with connect() as db, db.transaction():     # all of it happens, or none of it
        db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        db.execute("DROP TABLE IF EXISTS docs")
        db.execute("CREATE TABLE docs (id serial PRIMARY KEY, title text, body text, embedding vector(768))")
        for (title, body), v in zip(docs, vectors):
            db.execute("INSERT INTO docs (title, body, embedding) VALUES (%s, %s, %s::vector)",
                       (title, body, str(v)))
        clear(db)
    print(f"stored {len(docs)} chunks")

def search(query: str, k: int = 3) -> list[dict]:
    try:
        v = str(emb.embed_query(query))
    except Exception as e:     # the specs are tiny, so send all of them rather than fail
        print("embeddings failed:", type(e).__name__)
        return [{"title": t, "body": b, "score": 0.0} for t, b in chunks()]
    with connect() as db:
        rows = db.execute(
            "SELECT title, body, 1 - (embedding <=> %s::vector) FROM docs "
            "ORDER BY embedding <=> %s::vector LIMIT %s", (v, v, k)).fetchall()
    return [{"title": t, "body": b, "score": round(s, 3)} for t, b, s in rows]

if __name__ == "__main__":
    if sys.argv[1] == "ingest":
        ingest()
    else:
        for hit in search(sys.argv[1]):
            print(hit["score"], hit["title"])
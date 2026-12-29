import chromadb
from dexter.rag import chunks, emb

col = chromadb.PersistentClient(path=".chroma").get_or_create_collection("specs")

def ingest():
    docs = list(chunks())
    col.upsert(ids=[t for t, _ in docs], documents=[b for _, b in docs],
               embeddings=emb.embed_documents([b for _, b in docs]))

def search(query: str, k: int = 3) -> list[str]:
    return col.query(query_embeddings=[emb.embed_query(query)], n_results=k)["ids"][0]

if __name__ == "__main__":
    ingest()
    print(search("which rows need manual review?"))
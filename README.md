# Dexter

Ask for a data rule in plain English. Dexter writes the SQL, shows a sample and releases the file only after you approve it.

A personal demo. All data is made up.

**[Try it](https://labs.rishabhv.com/dexter/)** (the free server sleeps, so the first visit takes about a minute)

![A preview of all refunds, waiting for approval](docs/preview.png)

## Architecture

```mermaid
flowchart TB
    web["React page"] -->|"/api/chat, /api/decision"| api["FastAPI"]
    api --> router["Chat router<br/>chat, data or refuse"]
    router -->|data| agent["LangGraph agent"]
    router --> llm["LLM path<br/>main model, then fallback"]
    agent --> llm
    agent --> client["MCP client<br/>tools_client.py"]
    client -->|"Mac: MCP over stdio<br/>hosted: direct call"| tools["Tools<br/>search, validate, preview, export"]
    tools --> guard["SQLGlot validator<br/>no LLM"]
    guard --> engine["PySpark on a Mac<br/>DuckDB when hosted"]
    engine --> csv[("transactions.csv")]
    tools --> db[("PostgreSQL + pgvector<br/>specs")]
    agent --> db2[("PostgreSQL<br/>rule cache, checkpoints")]
    api --> db3[("PostgreSQL<br/>audit, daily usage")]
    specs["data/specs/*.md"] -.->|"ingest, run by hand:<br/>chunk and embed"| db
```

The three PostgreSQL boxes are one database.

## Agent graph

```mermaid
flowchart TB
    begin((start)) --> recall
    recall -->|cached rule| check
    recall -->|no match| retrieve
    retrieve --> generate
    generate --> check
    check -->|passed| preview
    check -->|cached rule failed| retrieve
    check -->|failed, under 3 tries| generate
    check -->|failed 3 times| give_up
    preview --> approve
    approve -->|approved| export
    approve -->|rejected| done((done))
    export --> done
    give_up --> done
```

## Approval: pause and resume

```mermaid
sequenceDiagram
    participant P as React page
    participant A as FastAPI
    participant G as LangGraph
    participant D as PostgreSQL
    P->>A: POST /api/chat
    A->>G: start the graph
    G->>D: save checkpoint
    G-->>A: interrupted at approve
    A-->>P: rule, 3 sample rows, row count
    Note over P: a person reads the rule
    P->>A: POST /api/decision (thread_id, rule_id, approved)
    A->>G: check the rule_id, then resume
    G->>D: load checkpoint
    G-->>A: approved and file, or rejected
    A->>D: write the audit row
    A-->>P: result
```

The page never talks to LangGraph directly. More detail, in nine pages: [docs/architecture.drawio](docs/architecture.drawio) (open it in [draw.io](https://app.diagrams.net/)).

## Safety

- A rule must be one `SELECT` from the view `input`, with known columns and allowed functions. Joins and `WITH RECURSIVE` are refused.
- The engine then plans the rule without running it.
- Before approval you see 3 sample rows and the row count. The full file (up to 1000 rows) needs approval.
- The models get the request, the specs, the column names and earlier chat text. They do not get the data rows.
- When hosted, each DuckDB query runs in a separate process with an empty environment and a time limit.
- The API limits request size, model requests per day and tokens per day.

## Semantic cache

An approved rule can be reused without calling a model to write it. All of these must hold:

- It is the first data request in the chat.
- The words that matter are the same, so "Show all refunds" matches "list every refund".
- The embeddings are similar enough (`CACHE_LIMIT`).
- The request has no relative date such as "last week".

A reused rule still needs approval. Loading new specs empties the cache. With `CACHE_SAVE=1`, an approved rule is saved if the main model wrote it for the first data request of a chat, and a rejected reused rule is removed. The hosted demo only reads the cache.

## Mac and hosted

| | Mac | Hosted |
|---|---|---|
| Engine | PySpark | DuckDB |
| Tools | MCP server over stdio | same functions, called directly |
| Main model | gpt-oss-120b on Groq | the same |
| Fallback model | llama3.1:8b on Ollama | llama-3.3-70b on Cloudflare Workers AI |
| Embeddings | nomic-embed-text | bge-base-en-v1.5 |
| Database | PostgreSQL in Docker | Neon |

The main model is skipped for 60 seconds after 3 failures in a row. The API runs on Render and the page is served from `labs.rishabhv.com`.

## API

| Endpoint | What it does |
|---|---|
| `GET /api/health` | Says the server is up |
| `POST /api/chat` | Takes `message`, `thread_id` and `history`. Returns a reply, or a rule with its preview |
| `POST /api/decision` | Takes `thread_id`, `rule_id` and `approved`. Returns the result |

## Run it on a Mac

You need Python 3.13, Node, Java 21, Docker, [Ollama](https://ollama.com) (running) and a [Groq](https://console.groq.com) API key.

```bash
git clone https://github.com/rishabh8cs/dexter && cd dexter
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
docker run -d --name dexter-db -p 5432:5432 -e POSTGRES_USER=dexter -e POSTGRES_PASSWORD=dexter -e POSTGRES_DB=dexter pgvector/pgvector:pg17
ollama pull nomic-embed-text && ollama pull llama3.1:8b
```

Create `.env` in the project folder:

```bash
GROQ_API_KEY=your-key
MAIN_MODEL=openai/gpt-oss-120b
MAIN_URL=https://api.groq.com/openai/v1
FALLBACK_MODEL=llama3.1:8b
FALLBACK_URL=http://localhost:11434/v1
FALLBACK_KEY=ollama
EMBED_MODEL=nomic-embed-text
EMBED_URL=http://localhost:11434/v1
EMBED_KEY=ollama
DATABASE_URL=postgresql://dexter:dexter@localhost:5432/dexter
CACHE_SAVE=1
CACHE_LIMIT=0.72
```

Load the settings and the specs, then start the API:

```bash
set -a; . ./.env; set +a
python -m dexter.rag ingest
uvicorn dexter.api:app --port 8000
```

In a second terminal, start the page and open http://localhost:5173:

```bash
cd web && npm install && npm run dev
```

## Tests

```bash
python -m pytest tests
```

The models, the tool process and the database are replaced in the API tests, so no `.env` is needed. The PySpark tests need Java.

## Project folders

- `dexter/`: API, chat router, agent graph, validator, cache, tools and engines
- `web/`: React page
- `data/`: 20 made-up transactions and the specs
- `tests/`: tests
- `docs/`: diagrams and screenshot
- `render.yaml`: settings for the hosted version

## Limits

- No logins. The list of past chats is kept in the visitor's browser. The server also stores requests and rules, in checkpoints and audit rows.
- One API process, built for a small demo.
- Later messages in a chat do not use the cache.
- Rules read one table. No joins.

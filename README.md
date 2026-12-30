# Dexter

Ask for a data rule in plain English. Dexter writes the SQL, shows a sample and releases the file only after you approve it.

A personal demo. All data is made up.

[Try it](https://labs.rishabhv.com/dexter/)

## How it works

1. LangGraph looks for an approved rule in a semantic cache, or retrieves the specs from PostgreSQL with pgvector.
2. A model writes one SQL rule.
3. SQLGlot checks that the rule is read-only.
4. The rule runs for a preview, on PySpark locally and DuckDB when hosted.
5. You approve or reject it. Only an approved rule produces a CSV.

Diagrams: [docs/architecture.drawio](docs/architecture.drawio)

## Code

- `dexter/`: FastAPI app, agent graph, validator and MCP server
- `web/`: React page
- `data/`: made-up transactions and specs
- `tests/`: `pip install -r requirements.txt`, then `python -m pytest tests` (the PySpark tests need Java)
- `render.yaml`: settings for the hosted version

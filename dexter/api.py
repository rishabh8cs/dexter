import json, os, uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field
from dexter.graph import build

@asynccontextmanager
async def lifespan(app):
    async with AsyncConnectionPool(os.environ["DATABASE_URL"], max_size=5, open=False,
                                   kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}) as pool:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        async with pool.connection() as db:
            await db.execute("CREATE TABLE IF NOT EXISTS audit (id serial PRIMARY KEY, at timestamptz DEFAULT now(), "
                             "thread_id text, request text, rule jsonb, model text, attempts int, status text)")
        app.state.pool, app.state.graph = pool, build(saver)
        yield

app = FastAPI(title="Dexter POC", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["content-type"])

class Chat(BaseModel):
    message: str = Field(min_length=3, max_length=500)
    thread_id: str | None = None

class Decision(BaseModel):
    thread_id: str
    approved: bool

def view(thread_id, s):
    waiting = "__interrupt__" in s
    return {"thread_id": thread_id, "status": "waiting_for_approval" if waiting else s["status"],
            "rule": s.get("rule"), "errors": s.get("errors"), "rows": s.get("rows"), "model": s.get("model"),
            "attempts": s.get("attempts"), "sources": [h["title"] for h in s.get("specs", [])]}

@app.get("/api/health")
async def health():
    return {"ok": True}

@app.post("/api/chat")
async def chat(body: Chat):
    thread_id = body.thread_id or str(uuid.uuid4())
    try:
        s = await app.state.graph.ainvoke({"request": body.message}, {"configurable": {"thread_id": thread_id}})
    except Exception as e:
        print("chat failed:", repr(e))
        raise HTTPException(503, "Dexter could not answer right now.")
    return view(thread_id, s)

@app.post("/api/decision")
async def decision(body: Decision):
    config = {"configurable": {"thread_id": body.thread_id}}
    if "approve" not in (await app.state.graph.aget_state(config)).next:
        raise HTTPException(409, "Nothing is waiting for approval in this chat.")
    s = await app.state.graph.ainvoke(Command(resume={"approved": body.approved}), config)
    async with app.state.pool.connection() as db:
        await db.execute("INSERT INTO audit (thread_id, request, rule, model, attempts, status) VALUES (%s,%s,%s,%s,%s,%s)",
                         (body.thread_id, s["request"], json.dumps(s["rule"]), s["model"], s["attempts"], s["status"]))
    return view(body.thread_id, s)
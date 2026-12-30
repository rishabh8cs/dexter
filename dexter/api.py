import hashlib, hmac, json, os, uuid
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field, StringConstraints
from dexter.chat import quick, route
from dexter.graph import build

@asynccontextmanager
async def lifespan(app):
    # check: Neon drops idle connections when it sleeps, so each one is tested before use
    async with AsyncConnectionPool(os.environ["DATABASE_URL"], min_size=1, max_size=5, open=False,
                                   check=AsyncConnectionPool.check_connection,
                                   kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}) as pool:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        async with pool.connection() as db:
            await db.execute("CREATE TABLE IF NOT EXISTS audit (id serial PRIMARY KEY, at timestamptz DEFAULT now(), "
                             "thread_id text, request text, rule jsonb, model text, attempts int, status text)")
            await db.execute("ALTER TABLE audit ADD COLUMN IF NOT EXISTS reused_from text")
            await db.execute("CREATE TABLE IF NOT EXISTS usage (day date PRIMARY KEY, n int NOT NULL)")
        app.state.pool, app.state.graph = pool, build(saver)
        yield

MAX_BODY = 8192                      # bytes. A message and six history turns are far smaller
KEY = hashlib.sha256(os.getenv("DATABASE_URL", "").encode()).digest()
busy: set[str] = set()               # chats with a data step running. One process serves the demo

def sign(raw: str) -> str:
    return f"{raw}.{hmac.new(KEY, raw.encode(), 'sha256').hexdigest()[:16]}"

def issued(thread_id: str | None) -> bool:
    return bool(thread_id) and thread_id.isascii() and thread_id == sign(thread_id.split(".")[0])

@asynccontextmanager
async def only_one(thread_id: str):
    if thread_id in busy:
        raise HTTPException(409, "Dexter is still working on your last step.")
    busy.add(thread_id)
    try:
        yield
    finally:
        busy.discard(thread_id)

async def count_request() -> int:
    """Model requests today, for the whole site. Kept in the database, so a restart does not reset it."""
    async with app.state.pool.connection() as db:
        cursor = await db.execute("INSERT INTO usage (day, n) VALUES (current_date, 1) "
                                  "ON CONFLICT (day) DO UPDATE SET n = usage.n + 1 RETURNING n")
        return (await cursor.fetchone())["n"]

class LimitBody:
    """Refuses large requests before reading them."""
    def __init__(self, app):
        self.app = app
    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST":
            length = dict(scope["headers"]).get(b"content-length", b"")
            if not length.isdigit():
                return await JSONResponse({"detail": "Content-Length is required."}, 411)(scope, receive, send)
            if int(length) > MAX_BODY:
                return await JSONResponse({"detail": "That request is too large."}, 413)(scope, receive, send)
        await self.app(scope, receive, send)

app = FastAPI(title="Dexter POC", lifespan=lifespan)
app.add_middleware(LimitBody)       # added first, so CORS wraps it and the page can read the refusal
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["content-type"])

class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=500)

class Chat(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    thread_id: str | None = None
    history: list[Turn] = Field(default=[], max_length=6)

class Decision(BaseModel):
    thread_id: str = Field(max_length=64)
    rule_id: str = Field(max_length=64)
    approved: bool

def view(thread_id, s):
    waiting = "__interrupt__" in s
    return {"thread_id": thread_id, "kind": "rule", "status": "waiting_for_approval" if waiting else s["status"],
            "rule": s.get("rule"), "errors": s.get("errors"), "rows": s.get("rows"), "model": s.get("model"),
            "total": s.get("total", 0), "file": s.get("file", []),
            "attempts": s.get("attempts"), "sources": [h["title"] for h in s.get("specs", [])],
            "reused_from": s.get("reused_from")}

@app.get("/api/health")
async def health():
    return {"ok": True}

def reply(thread_id, answer):
    return {"thread_id": thread_id, "kind": "reply", "reply": answer.reply or "Hi, what can I do for you?"}

@app.post("/api/chat")
async def chat(body: Chat):
    thread_id = body.thread_id if issued(body.thread_id) else sign(uuid.uuid4().hex)
    if greeting := quick(body.message):
        return reply(thread_id, greeting)
    try:
        if await count_request() > int(os.getenv("DAILY_REQUESTS", "100")):
            raise HTTPException(429, "Dexter has used up today's requests. Come back tomorrow.")
        answer = await route(body.message, [t.model_dump() for t in body.history])
        if answer.kind != "data":          # the graph is not touched, so a rule waiting for approval stays
            return reply(thread_id, answer)
        async with only_one(thread_id):
            s = await app.state.graph.ainvoke({"request": body.message}, {"configurable": {"thread_id": thread_id}})
    except HTTPException:
        raise
    except Exception as e:
        print("chat failed:", repr(e))
        raise HTTPException(503, "Dexter could not answer right now.")
    return view(thread_id, s)

@app.post("/api/decision")
async def decision(body: Decision):
    config = {"configurable": {"thread_id": body.thread_id}}
    async with only_one(body.thread_id):   # so two clicks cannot both release the file
        try:
            state = await app.state.graph.aget_state(config)
            if state.next and state.values["rule"]["id"] != body.rule_id:
                raise HTTPException(409, "That rule is no longer the one waiting for approval.")
            if "approve" in state.next:
                step = Command(resume={"approved": body.approved})
            elif "export" in state.next and body.approved:
                step = None                # approved earlier but the file failed, so run that step again
            elif "export" in state.next:
                raise HTTPException(409, "This rule is already approved.")
            else:
                raise HTTPException(409, "Nothing is waiting for approval in this chat.")
            s = await app.state.graph.ainvoke(step, config)
        except HTTPException:
            raise
        except Exception as e:
            print("decision failed:", repr(e))
            raise HTTPException(503, "Dexter could not finish that. Try the same button again.")
        try:
            async with app.state.pool.connection() as db:
                await db.execute("INSERT INTO audit (thread_id, request, rule, model, attempts, status, reused_from) "
                                 "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                                 (body.thread_id, s["request"], json.dumps(s["rule"]), s["model"], s["attempts"], s["status"], s.get("reused_from")))
        except Exception as e:             # the decision already happened, so still hand over the result
            print("audit failed:", repr(e), body.thread_id, s["status"], json.dumps(s["rule"]))
    return view(body.thread_id, s)

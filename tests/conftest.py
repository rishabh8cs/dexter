"""A real API and graph, with the models, the tool process and the database replaced."""
import asyncio
import os
from contextlib import asynccontextmanager

import pytest
from langgraph.checkpoint.memory import InMemorySaver

# Dummy settings, so the tests run without a .env file. Nothing here is ever called.
for name in ("DATABASE_URL", "MAIN_URL", "MAIN_MODEL", "GROQ_API_KEY", "FALLBACK_URL", "FALLBACK_MODEL", "FALLBACK_KEY",
             "EMBED_URL", "EMBED_MODEL", "EMBED_KEY"):
    os.environ.setdefault(name, "http://localhost:9/unused")

from dexter import api, chat
from dexter import graph as g
from dexter.llm import Rule


class Db:
    def __init__(self, pool):
        self.pool = pool

    async def execute(self, sql, params=None):
        if "usage" in sql:
            self.pool.used += 1
        else:
            self.pool.audits.append(params)
        used = self.pool.used

        class Cursor:
            async def fetchone(self):
                return {"n": used}

        return Cursor()


class Pool:
    def __init__(self):
        self.used, self.audits = 0, []

    @asynccontextmanager
    async def connection(self):
        yield Db(self)


class App:
    def __init__(self, monkeypatch):
        self.calls, self.thread_id, self.sql, self.fail_export = [], None, "SELECT txn_id FROM input", False
        self.pool = Pool()
        self.hit, self.saved = None, []    # what the cache returns, and what gets saved

        async def call(name, **args):
            self.calls.append((name, args))
            await asyncio.sleep(0)
            if name == "export_rule" and self.fail_export:
                self.fail_export = False
                raise RuntimeError("tool process died")
            errors = ["bad rule"] if args.get("sql") == "BAD" else []
            return {"search_specs": {"hits": []}, "validate_rule": {"errors": errors},
                    "preview_rule": {"rows": [], "total": 1}, "export_rule": {"rows": [{"txn_id": "T1"}]}}[name]

        async def write_rule(prompt):
            return Rule(name="r", explanation="e", sql=self.sql), "main"

        async def structured(prompt, schema):
            kind = "refuse" if prompt[-1][1] == "delete all rows" else "data"
            return schema(kind=kind, reply="" if kind == "data" else "No"), "main"

        def lookup(request):
            if isinstance(self.hit, Exception):
                raise self.hit
            return self.hit

        monkeypatch.setattr(g, "lookup", lookup)
        monkeypatch.setattr(g, "save", lambda request, rule, specs: self.saved.append(request))
        monkeypatch.setattr(g, "forget", self.saved.remove)
        monkeypatch.setattr(g, "CAN_SAVE", False)
        monkeypatch.setattr(g, "call", call)
        monkeypatch.setattr(g, "write_rule", write_rule)
        monkeypatch.setattr(chat, "structured", structured)
        api.app.state.graph, api.app.state.pool = g.build(InMemorySaver()), self.pool

    @property
    def names(self):
        return [name for name, _ in self.calls]

    async def chat(self, message):
        out = await api.chat(api.Chat(message=message, thread_id=self.thread_id))
        self.thread_id = out["thread_id"]
        return out

    async def decide(self, rule, approved=True):
        return await api.decision(api.Decision(thread_id=self.thread_id, rule_id=rule["rule"]["id"], approved=approved))

    def send(self, message):
        return asyncio.run(self.chat(message))


@pytest.fixture
def app(monkeypatch):
    return App(monkeypatch)

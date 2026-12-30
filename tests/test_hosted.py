"""What a public server needs: exact approvals, a daily cap, small requests, and no tool process."""
import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from dexter import api, chat, llm, rag, tools_client


def test_approval_names_the_exact_rule(app):
    async def scenario():
        first = await app.chat("show all refunds")
        second = await app.chat("now only the ones in USD")     # replaces the rule waiting for approval
        with pytest.raises(HTTPException) as stale:
            await app.decide(first)
        assert stale.value.status_code == 409 and "export_rule" not in app.names
        assert (await app.decide(second))["status"] == "approved"

    asyncio.run(scenario())


def test_approval_works_only_once(app):
    async def scenario():
        rule = await app.chat("show all refunds")
        results = await asyncio.gather(*[app.decide(rule) for _ in range(3)], return_exceptions=True)
        assert [r.status_code for r in results if isinstance(r, HTTPException)] == [409, 409]
        assert app.names.count("export_rule") == 1 and len(app.pool.audits) == 1
        with pytest.raises(HTTPException):
            await app.decide(rule)

    asyncio.run(scenario())


def test_only_chat_ids_made_by_the_server_are_used(app):
    out = asyncio.run(api.chat(api.Chat(message="show all refunds", thread_id="1")))
    assert out["thread_id"] != "1"
    app.thread_id = out["thread_id"]
    assert app.send("thanks")["thread_id"] == out["thread_id"]


def test_daily_cap(app, monkeypatch):
    monkeypatch.setenv("DAILY_REQUESTS", "2")
    app.send("show all refunds")
    app.send("show all refunds")
    with pytest.raises(HTTPException) as full:
        app.send("show all refunds")
    assert full.value.status_code == 429
    assert app.send("hi")["reply"]                              # greetings cost nothing, so they still work


@pytest.mark.parametrize("message", ["hi", "Hello!", "  hey  ", "thanks", "thank you.", "good morning"])
def test_greetings_need_no_model(app, monkeypatch, message):
    async def down(prompt, schema):
        raise AssertionError("no model call expected")

    monkeypatch.setattr(chat, "structured", down)
    assert app.send(message)["reply"] and app.pool.used == 0


def test_greeting_with_a_request_goes_to_the_model(app):
    assert app.send("hi, show all refunds")["kind"] == "rule"


def test_big_requests_are_refused(app):
    client = TestClient(api.app)
    res = client.post("/api/chat", content=b"x" * 20000,
                      headers={"content-type": "application/json", "origin": "http://localhost:5173"})
    assert res.status_code == 413 and res.headers["access-control-allow-origin"]
    assert client.post("/api/chat", content=iter([b"x" * 20000]),
                       headers={"content-type": "application/json"}).status_code == 411


def test_hosted_tools_run_without_a_tool_process(monkeypatch):
    monkeypatch.setenv("PREVIEW_ENGINE", "duckdb")
    monkeypatch.setattr(tools_client, "stdio_client", None)
    out = asyncio.run(tools_client.call("validate_rule", sql="SELECT * FROM salaries"))
    assert out["errors"]


def test_search_sends_every_spec_when_embeddings_fail(monkeypatch):
    def down(query):
        raise RuntimeError("quota")

    monkeypatch.setattr(rag.emb.__class__, "embed_query", lambda self, q: down(q))
    assert len(rag.search("refunds")) == len(list(rag.chunks()))


@pytest.mark.parametrize("setting, expected", [(None, "json_schema"), ("function_calling", "function_calling")])
def test_backup_model_can_be_asked_another_way(monkeypatch, setting, expected):
    """Llama on Workers AI ignores the system prompt under json_schema and labels everything as data."""
    used = []

    async def ask(model, prompt, schema, method="json_schema"):
        used.append(method)
        if len(used) == 1:
            raise RuntimeError("main down")
        return "ok"

    monkeypatch.setattr(llm, "ask", ask)
    monkeypatch.setattr(llm, "main_model", lambda: None)
    monkeypatch.setattr(llm, "fallback_model", lambda: None)
    monkeypatch.setattr(llm, "breaker", llm.Breaker())
    monkeypatch.delenv("FALLBACK_METHOD", raising=False)
    if setting:
        monkeypatch.setenv("FALLBACK_METHOD", setting)
    assert asyncio.run(llm.structured("p", llm.Rule)) == ("ok", "fallback")
    assert used == ["json_schema", expected]

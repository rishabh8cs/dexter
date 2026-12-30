"""Human in the loop: the full result exists only after a person approves."""
import asyncio

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from dexter import graph as g
from dexter.llm import Rule
from dexter.mcp_server import export_rule, preview_rule


def test_preview_shows_three_rows_and_the_total():
    out = preview_rule("SELECT txn_id FROM input")
    assert len(out["rows"]) == 3
    assert out["total"] == 20


def test_export_returns_every_row():
    assert len(export_rule("SELECT txn_id FROM input")["rows"]) == 20


def test_export_refuses_unsafe_sql():
    out = export_rule("DROP TABLE input")
    assert out["errors"] and out["rows"] == []


@pytest.fixture
def chat(monkeypatch):
    """The real graph, with the model and the tool process replaced."""
    calls = []

    async def call(name, **args):
        calls.append(name)
        return {"search_specs": {"hits": []}, "validate_rule": {"errors": []},
                "preview_rule": {"rows": [{"txn_id": "T1"}], "total": 20},
                "export_rule": {"rows": [{"txn_id": "T1"}, {"txn_id": "T2"}]}}[name]

    async def write_rule(prompt):
        return Rule(name="r", explanation="e", sql="SELECT txn_id FROM input"), "main"

    monkeypatch.setattr(g, "call", call)
    monkeypatch.setattr(g, "write_rule", write_rule)
    graph, config = g.build(InMemorySaver()), {"configurable": {"thread_id": "t"}}
    run = lambda value: asyncio.run(graph.ainvoke(value, config))
    return run, calls


def test_no_file_while_waiting(chat):
    run, calls = chat
    s = run({"request": "x"})
    assert "__interrupt__" in s and not s.get("file")
    assert "export_rule" not in calls


def test_approve_releases_the_file(chat):
    run, _ = chat
    run({"request": "x"})
    s = run(Command(resume={"approved": True}))
    assert s["status"] == "approved" and len(s["file"]) == 2


def test_reject_never_exports(chat):
    run, calls = chat
    run({"request": "x"})
    s = run(Command(resume={"approved": False}))
    assert s["status"] == "rejected" and not s.get("file")
    assert "export_rule" not in calls


def test_follow_up_drops_the_earlier_file(chat):
    run, _ = chat
    run({"request": "x"})
    run(Command(resume={"approved": True}))
    assert not run({"request": "y"})["file"]

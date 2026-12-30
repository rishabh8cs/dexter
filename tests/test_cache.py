"""The recall step: a reused rule still needs a person, and the cache can never block a request."""
import asyncio

from dexter import graph as g
from dexter.cache import key

HIT = {"request": "Show all refunds", "rule": {"name": "r", "explanation": "e", "sql": "SELECT txn_id FROM input"}}


def test_a_hit_skips_the_model_but_waits_for_approval(app):
    app.hit = HIT
    out = app.send("list every refund")
    assert out["status"] == "waiting_for_approval" and out["model"] == "cache"
    assert out["reused_from"] == "Show all refunds" and out["rule"]["id"]
    assert app.names == ["validate_rule", "preview_rule"]
    done = asyncio.run(app.decide(out))
    assert done["status"] == "approved" and app.pool.audits[0][-1] == "Show all refunds"


def test_each_reuse_gets_its_own_id(app):
    app.hit = HIT
    first = app.send("list every refund")["rule"]["id"]
    app.thread_id = None
    assert app.send("list every refund")["rule"]["id"] != first and "id" not in HIT["rule"]


def test_a_reused_rule_that_fails_the_check_is_rewritten(app):
    app.hit = {"request": "Show all refunds", "rule": HIT["rule"] | {"sql": "BAD"}}
    out = app.send("list every refund")
    assert out["model"] == "main" and out["reused_from"] is None and out["attempts"] == 1
    assert app.names == ["validate_rule", "search_specs", "validate_rule", "preview_rule"]


def test_a_broken_cache_is_ignored(app):
    app.hit = RuntimeError("database is down")
    assert app.send("list every refund")["model"] == "main"


def test_a_follow_up_skips_the_cache(app):
    app.send("Flag large transactions")
    app.hit = HIT
    assert app.send("now only the ones in USD")["model"] == "main"


def test_nothing_is_saved_when_saving_is_off(app):
    asyncio.run(app.decide(app.send("Flag large transactions")))
    assert app.saved == []


def test_an_approved_main_rule_is_saved_when_saving_is_on(app, monkeypatch):
    monkeypatch.setattr(g, "CAN_SAVE", True)
    asyncio.run(app.decide(app.send("Flag large transactions")))
    assert app.saved == ["Flag large transactions"]


def test_key_keeps_the_words_that_change_the_rule():
    assert key("Show all refunds") == key("list every refund") != ""
    assert key("above 10000") != key("above 1000")
    assert key("Show refunds this week") == ""

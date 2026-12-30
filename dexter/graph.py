import asyncio, uuid
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from dexter.cache import CAN_SAVE, forget, lookup, save
from dexter.llm import write_rule
from dexter.tools_client import call
from dexter.validator import COLUMNS

class State(TypedDict, total=False):
    request: str
    specs: list[dict]
    rule: dict
    model: str
    errors: list[str]
    attempts: int
    rows: list[dict]          # preview sample
    total: int                # rows in the full result
    file: list[dict]          # full result, filled only after approval
    status: str
    followup: bool
    reused_from: str | None

async def recall(s: State):
    followup = bool(s.get("rule"))      # this chat already has a rule, so the request may depend on it
    new = {"followup": followup, "reused_from": None, "model": None, "specs": [], "attempts": 0,
           "errors": [], "rows": [], "total": 0, "file": [], "status": "working"}
    if followup:
        return new
    try:
        hit = await asyncio.wait_for(asyncio.to_thread(lookup, s["request"]), 10)
    except Exception as e:
        print("cache lookup failed:", type(e).__name__)
        return new                      # carry on without the cache
    if hit:
        new.update(rule=hit["rule"] | {"id": uuid.uuid4().hex}, model="cache", reused_from=hit["request"])
    return new

async def retrieve(s: State):
    found = await call("search_specs", query=s["request"])
    return {"specs": found["hits"], "errors": [], "model": None, "reused_from": None,
            "rule": s["rule"] if s["followup"] else None}   # drops a reused rule that failed the check

async def generate(s: State):
    prompt = ("Write one Spark SQL rule. Read only from the view `input`.\n"
              f"Columns: {COLUMNS}\n\nSpecs:\n" + "\n\n".join(h["body"] for h in s["specs"]))
    if s.get("rule"):
        prompt += f"\n\nPrevious rule in this chat: {s['rule']['sql']}"
    if s["errors"]:
        prompt += "\n\nThat rule failed these checks, fix them:\n" + "\n".join(s["errors"])
    rule, model = await write_rule(prompt + f"\n\nRequest: {s['request']}")
    return {"rule": rule.model_dump() | {"id": uuid.uuid4().hex},   # a person approves this id
            "model": model, "attempts": s["attempts"] + 1}

async def check(s: State):
    return await call("validate_rule", sql=s["rule"]["sql"])

async def preview(s: State):
    found = await call("preview_rule", sql=s["rule"]["sql"])
    return {"rows": found["rows"], "total": found["total"]}

def approve(s: State):
    answer = interrupt({"question": "Approve this rule?"})   # the graph stops here
    if CAN_SAVE:
        try:                        # .get: a chat that was waiting before this deploy lacks these fields
            if answer["approved"] and s["model"] == "main" and not s.get("followup", True):
                save(s["request"], s["rule"], s["specs"])
            elif not answer["approved"] and s.get("reused_from"):
                forget(s["reused_from"])
        except Exception as e:
            print("cache not updated:", type(e).__name__)
    return {"status": "approved" if answer["approved"] else "rejected"}

async def export(s: State):
    return {"file": (await call("export_rule", sql=s["rule"]["sql"]))["rows"]}

def after_approve(s: State):
    return "export" if s["status"] == "approved" else END

def give_up(s: State):
    return {"status": "failed"}

def after_recall(s: State):
    return "check" if s["model"] == "cache" else "retrieve"

def after_check(s: State):
    if not s["errors"]:
        return "preview"
    if s["model"] == "cache":
        return "retrieve"
    return "generate" if s["attempts"] < 3 else "give_up"

def build(checkpointer):
    g = StateGraph(State)
    for node in (recall, retrieve, generate, check, preview, approve, export, give_up):
        g.add_node(node.__name__, node)
    g.add_edge(START, "recall")
    g.add_conditional_edges("recall", after_recall, ["check", "retrieve"])
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", "check")
    g.add_conditional_edges("check", after_check, ["preview", "retrieve", "generate", "give_up"])
    g.add_edge("preview", "approve")
    g.add_conditional_edges("approve", after_approve, ["export", END])
    g.add_edge("export", END)
    g.add_edge("give_up", END)
    return g.compile(checkpointer=checkpointer)
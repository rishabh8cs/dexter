import uuid
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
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

async def retrieve(s: State):
    found = await call("search_specs", query=s["request"])
    return {"specs": found["hits"], "attempts": 0, "errors": [], "rows": [], "total": 0, "file": [], "status": "working"}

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
    return {"status": "approved" if answer["approved"] else "rejected"}

async def export(s: State):
    return {"file": (await call("export_rule", sql=s["rule"]["sql"]))["rows"]}

def after_approve(s: State):
    return "export" if s["status"] == "approved" else END

def give_up(s: State):
    return {"status": "failed"}

def after_check(s: State):
    if not s["errors"]:
        return "preview"
    return "generate" if s["attempts"] < 3 else "give_up"

def build(checkpointer):
    g = StateGraph(State)
    for node in (retrieve, generate, check, preview, approve, export, give_up):
        g.add_node(node.__name__, node)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", "check")
    g.add_conditional_edges("check", after_check, ["preview", "generate", "give_up"])
    g.add_edge("preview", "approve")
    g.add_conditional_edges("approve", after_approve, ["export", END])
    g.add_edge("export", END)
    g.add_edge("give_up", END)
    return g.compile(checkpointer=checkpointer)
import asyncio, sys
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from dexter.graph import build

async def main():
    graph = build(InMemorySaver())
    chat = {"configurable": {"thread_id": "test-1"}}
    request = sys.argv[1] if len(sys.argv) > 1 else "Flag large transactions"
    s = await graph.ainvoke({"request": request}, chat)
    print("reused from:", s["reused_from"])
    print(s["model"], s["rule"]["sql"], len(s["rows"]), "rows, waiting:", "__interrupt__" in s)
    s = await graph.ainvoke(Command(resume={"approved": True}), chat)
    print(s["status"])

asyncio.run(main())
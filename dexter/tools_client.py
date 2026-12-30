import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def call(name: str, **args) -> dict:
    if os.getenv("PREVIEW_ENGINE") == "duckdb":
        # Hosted: a second Python process per tool call does not fit, so call the same functions here.
        from dexter import mcp_server
        return await asyncio.to_thread(getattr(mcp_server, name), **args)
    server = StdioServerParameters(command=sys.executable, args=["-m", "dexter.mcp_server"],
                                   env=dict(os.environ))
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)
            if result.isError:
                raise RuntimeError(result.content[0].text)
            return json.loads(result.content[0].text)
import json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def call(name: str, **args) -> dict:
    server = StdioServerParameters(command=sys.executable, args=["-m", "dexter.mcp_server"],
                                   env=dict(os.environ))
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)
            if result.isError:
                raise RuntimeError(result.content[0].text)
            return json.loads(result.content[0].text)
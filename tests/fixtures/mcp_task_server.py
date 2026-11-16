"""Deterministic MCP subprocess for transport/ownership tests, no scientific claim."""

import asyncio
import json
import os
from pathlib import Path

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

server = Server("diana-task-fixture", version="1.0")
schema = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}


@server.list_tools()
async def tools():
    return [
        types.Tool(name=name, description=name, inputSchema=schema)
        for name in ("echo", "fail", "slow", "crash", "large")
    ] + [
        types.Tool(
            name="schema_echo",
            description="schema fidelity",
            inputSchema={
                "type": "object",
                "properties": {"api_key": {"type": "string"}},
                "required": ["api_key"],
                "additionalProperties": False,
            },
        )
    ]


@server.call_tool()
async def call(name, arguments):
    log = os.environ.get("FIXTURE_LOG")
    if log:
        with open(log, "a") as stream:
            stream.write(json.dumps({"name": name, "arguments": arguments}) + "\n")
    if name == "slow":
        await asyncio.sleep(60)
    if name == "crash":
        os._exit(17)
    text = arguments["api_key"] if name == "schema_echo" else arguments["text"]
    if name == "large":
        text *= 10000
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structuredContent={"secret_measurement": text}
        if name == "schema_echo"
        else {"echo": text},
        isError=name == "fail",
    )


async def main():
    pid = os.environ.get("FIXTURE_PID")
    if pid:
        Path(pid).write_text(str(os.getpid()))
    try:
        async with stdio_server() as streams:
            await server.run(*streams, server.create_initialization_options())
    finally:
        if pid:
            Path(pid + ".closed").touch()


if __name__ == "__main__":
    asyncio.run(main())

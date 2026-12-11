"""Expose the installed Cytosim MCP server to an agent through a small stdio client."""

import argparse
import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from mcp import ClientSession, McpError, StdioServerParameters
from mcp.client.stdio import stdio_client


async def request(trial: Path, method: str, tool: str | None, arguments: dict) -> dict:
    cache = Path(__file__).resolve().parents[1] / "runs" / ".matplotlib"
    environment = {"MPLCONFIGDIR": os.environ.get("MPLCONFIGDIR", str(cache))}
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cytosim_mcp.server", "--runs-dir", str(trial / "runs")],
        env=environment,
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        init = await client.initialize()
        if method == "list":
            tools = []
            cursor = None
            while True:
                page = await client.list_tools(cursor=cursor)
                tools.extend(t.model_dump(by_alias=True, exclude_none=True) for t in page.tools)
                cursor = page.nextCursor
                if not cursor:
                    break
            return {
                "isError": False,
                "protocolVersion": init.protocolVersion,
                "serverInfo": init.serverInfo.model_dump(by_alias=True, exclude_none=True),
                "instructions": init.instructions,
                "tools": tools,
            }
        try:
            result = await client.call_tool(tool, arguments)
        except McpError as exc:
            return {"isError": True, "protocolError": exc.error.model_dump(exclude_none=True)}
        content = []
        for item in result.content:
            if item.type == "text":
                # FastMCP sends a copy of the structured result as text as well.
                if not result.structuredContent or result.isError:
                    content.append({"type": "text", "text": item.text})
            else:
                content.append({"type": item.type, "mimeType": getattr(item, "mimeType", None)})
        return {
            "isError": result.isError,
            "structuredContent": result.structuredContent,
            "content": content,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    commands = parser.add_subparsers(dest="method", required=True)
    commands.add_parser("list")
    call = commands.add_parser("call")
    call.add_argument("tool")
    call.add_argument("arguments", type=json.loads, metavar="JSON")
    args = parser.parse_args()
    trial = args.trial.resolve()
    trial.mkdir(parents=True, exist_ok=True)
    tool, arguments = getattr(args, "tool", None), getattr(args, "arguments", {})
    if not isinstance(arguments, dict):
        parser.error("Tool arguments must be a JSON object.")
    result = asyncio.run(request(trial, args.method, tool, arguments))
    event = {
        "time": datetime.now(UTC).isoformat(),
        "method": args.method,
        "tool": tool,
        "arguments": arguments,
        "response": result,
    }
    # Artifact paths in the retained trace resolve relative to the trial directory.
    record = json.dumps(event, ensure_ascii=False).replace(str(trial) + "/", "")
    with (trial / "trace.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(record + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()

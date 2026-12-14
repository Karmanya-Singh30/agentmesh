"""MCP adapter: list a server's one-string tools, call one over streamable HTTP."""

import json
from contextlib import asynccontextmanager
from time import perf_counter

import anyio
import httpx2
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client

from agentmesh.registry import (
    DEADLINE,
    MAX_DESCRIPTION,
    MAX_NAME,
    MAX_RESULT,
    MAX_TOOLS,
    CallResult,
    Entry,
    RegistrationError,
    require_local_url,
)

MAX_PAGES = 10  # tools/list pages


@asynccontextmanager
async def _connect(url: str):
    require_local_url(url)
    # trust_env=False: an HTTP_PROXY variable must not carry loopback traffic elsewhere.
    # Redirects: the SDK only follows ones that stay on the same scheme, host and port.
    async with httpx2.AsyncClient(trust_env=False, timeout=DEADLINE) as http:
        async with Client(streamable_http_client(url, http_client=http), cache=None) as client:
            yield client


def _describe(error: BaseException) -> str:
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return f"{type(error).__name__}: {error}"[:MAX_RESULT]


def _string_argument(schema: dict) -> str | None:
    """The argument name if the tool takes exactly one argument and it is a string."""
    properties = schema.get("properties")
    if not isinstance(properties, dict) or len(properties) != 1:
        return None
    [(argument, spec)] = properties.items()
    if not isinstance(spec, dict) or spec.get("type") != "string":
        return None
    required = schema.get("required", [])
    return argument if required in ([], [argument]) else None


async def list_tools(url: str) -> list[tuple[str, str, str]]:
    """(entry name, description, card_json) for every usable tool on the server."""
    require_local_url(url)
    try:
        with anyio.fail_after(DEADLINE):
            async with _connect(url) as client:
                info = client.server_info
                tools, cursor = [], None
                for _ in range(MAX_PAGES):
                    page = await client.list_tools(cursor=cursor)
                    tools += page.tools
                    cursor = page.next_cursor
                    if cursor is None or len(tools) > MAX_TOOLS:
                        break
    except Exception as error:  # trust boundary
        raise RegistrationError(f"MCP server at {url!r} failed: {_describe(error)}") from error
    if len(tools) > MAX_TOOLS:
        raise RegistrationError(f"MCP server at {url!r} lists over {MAX_TOOLS} tools")
    if info is None or not info.name.strip():
        raise RegistrationError(f"MCP server at {url!r} did not give its name")

    found = {}
    for tool in tools:
        argument = _string_argument(tool.input_schema)
        name = f"{info.name}.{tool.name}"
        description = tool.description or ""
        # Skip here what Registry.add would refuse, so one bad tool does not lose the rest.
        if argument is None or len(name) > MAX_NAME or not 0 < len(description.strip()) <= MAX_DESCRIPTION:
            continue
        card = json.dumps({"tool": tool.name, "argument": argument})
        found[name] = (name, description[:MAX_DESCRIPTION], card)
    return list(found.values())


async def call(entry: Entry, text: str) -> CallResult:
    start = perf_counter()
    try:
        card = json.loads(entry.card_json)
        with anyio.fail_after(DEADLINE):
            async with _connect(entry.url) as client:
                result = await client.call_tool(card["tool"], {card["argument"]: text})
        reply = "\n".join(block.text for block in result.content if block.type == "text")
        if not reply and result.structured_content is not None:
            reply = json.dumps(result.structured_content)
        success = not result.is_error
    except Exception as error:  # trust boundary: whatever the server does is a failed call
        success, reply = False, _describe(error)
    return CallResult(success, reply[:MAX_RESULT], (perf_counter() - start) * 1000)

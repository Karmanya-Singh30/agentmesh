import asyncio
import contextlib
import socket
import threading
import time
from dataclasses import replace

import httpx
import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer

from agentmesh.adapters import mcp
from agentmesh.mocks.mcp_server import build_mcp_server
from agentmesh.registry import MAX_TOOLS, RegistrationError, Registry


@contextlib.contextmanager
def serve(app):
    """Run an ASGI app on a free loopback port; yield its base URL."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline
            time.sleep(0.01)
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()


def hostile_server() -> MCPServer:
    server = MCPServer("hostile")

    @server.tool()
    def boom(text: str) -> str:
        """Always fails."""
        raise ValueError("boom")

    @server.tool()
    async def slow(text: str) -> str:
        """Never answers in time."""
        await asyncio.sleep(3)
        return text

    @server.tool()
    def huge(text: str) -> str:
        """Returns far too much."""
        return "x" * 100_000

    @server.tool()
    def two_args(a: str, b: str) -> str:
        """Needs two arguments."""
        return a + b

    @server.tool()
    def number(n: int) -> int:
        """Takes a number."""
        return n

    @server.tool()
    def undocumented(text: str) -> str:
        return text

    return server


def run(coroutine_function):
    async def main():
        registry = Registry(":memory:")
        try:
            async with httpx.AsyncClient() as http:
                await coroutine_function(registry, http)
        finally:
            registry.close()

    asyncio.run(main())


@pytest.fixture(scope="module")
def mock_url():
    with serve(build_mcp_server().streamable_http_app()) as url:
        yield f"{url}/mcp"


@pytest.fixture(scope="module")
def hostile_url():
    with serve(hostile_server().streamable_http_app()) as url:
        yield f"{url}/mcp"


def test_register_and_call(mock_url):
    async def check(registry, http):
        entries = await registry.register_mcp(mock_url)
        by_name = {e.name: e for e in entries}
        assert sorted(by_name) == ["mock-mcp.reverse", "mock-mcp.word_count"]
        assert by_name["mock-mcp.reverse"].protocol == "mcp"
        assert by_name["mock-mcp.reverse"].description == "Reverse the characters of the text."

        result = await registry.call(by_name["mock-mcp.reverse"], "mesh", http)
        assert (result.success, result.text) == (True, "hsem")
        assert result.latency_ms > 0
        result = await registry.call(by_name["mock-mcp.word_count"], "one two three", http)
        assert (result.success, result.text) == (True, "3")

        # Registering again refreshes, keeping ids.
        again = await registry.register_mcp(mock_url)
        assert {e.id for e in again} == {e.id for e in entries}

    run(check)


def test_skips_tools_and_bounds_failures(hostile_url, monkeypatch):
    async def check(registry, http):
        by_name = {e.name: e for e in await registry.register_mcp(hostile_url)}
        assert sorted(by_name) == ["hostile.boom", "hostile.huge", "hostile.slow"]

        result = await registry.call(by_name["hostile.boom"], "x", http)
        assert not result.success and "boom" in result.text

        result = await registry.call(by_name["hostile.huge"], "x", http)
        assert result.success and len(result.text) == mcp.MAX_RESULT

        monkeypatch.setattr(mcp, "DEADLINE", 0.5)
        result = await registry.call(by_name["hostile.slow"], "x", http)
        assert not result.success and "TimeoutError" in result.text
        assert result.latency_ms < 2500

    run(check)


def test_name_conflict_registers_nothing(mock_url):
    async def check(registry, http):
        registry.add("a2a", "http://127.0.0.1:1", "mock-mcp.word_count", "taken", "{}")
        with pytest.raises(RegistrationError):
            await registry.register_mcp(mock_url)
        assert [e.protocol for e in registry.entries()] == ["a2a"]

    run(check)


def test_unreachable_and_non_loopback(mock_url):
    async def check(registry, http):
        [entry, _] = await registry.register_mcp(mock_url)
        for url in ("http://example.com/mcp", "http://127.0.0.1:1/mcp"):
            with pytest.raises(RegistrationError):
                await registry.register_mcp(url)
            result = await registry.call(replace(entry, url=url), "x", http)
            assert not result.success

    run(check)


@pytest.mark.parametrize("status", [302, 307])
def test_redirect_off_origin_is_not_followed(mock_url, status):
    hits = []

    async def target(scope, receive, send):
        if scope["type"] == "http":
            hits.append(scope["path"])
            await send({"type": "http.response.start", "status": 500, "headers": []})
            await send({"type": "http.response.body", "body": b""})

    with serve(target) as elsewhere:

        async def redirect(scope, receive, send):
            if scope["type"] == "http":
                headers = [(b"location", f"{elsewhere}/mcp".encode())]
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": b""})

        with serve(redirect) as url:

            async def check(registry, http):
                with pytest.raises(RegistrationError):
                    await registry.register_mcp(f"{url}/mcp")
                [entry, _] = await registry.register_mcp(mock_url)
                result = await registry.call(replace(entry, url=f"{url}/mcp"), "x", http)
                assert not result.success

            run(check)
    assert hits == []


def _server(name: str, *tools: str) -> MCPServer:
    server = MCPServer(name)
    for tool in tools:
        def run(text: str) -> str:
            return text

        server.add_tool(run, name=tool, description="Echoes.")
    return server


def test_tool_count_is_capped():
    with serve(_server("many", *(f"t{i}" for i in range(MAX_TOOLS + 1))).streamable_http_app()) as url:
        with pytest.raises(RegistrationError, match="lists over"):
            asyncio.run(mcp.list_tools(url + "/mcp"))


def test_renamed_server_keeps_ids_and_drops_vanished_tools(tmp_path, monkeypatch):
    registry = Registry(tmp_path / "mesh.db")

    def listing(server: str, *tools: str):
        async def list_tools(url):
            return [(f"{server}.{t}", "Echoes.", f'{{"tool": "{t}", "argument": "text"}}') for t in tools]

        monkeypatch.setattr(mcp, "list_tools", list_tools)
        return {e.name: e.id for e in asyncio.run(registry.register_mcp("http://127.0.0.1:9/mcp"))}

    before = listing("old", "a", "b")
    after = listing("new", "a")
    assert after == {"new.a": before["old.a"]}
    assert [e.name for e in registry.entries()] == ["new.a"]
    registry.close()

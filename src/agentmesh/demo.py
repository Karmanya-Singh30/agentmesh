"""One-command demo: mock A2A agents, the mock MCP server and the dashboard, all on 127.0.0.1.

    python -m agentmesh.demo [--port 8000]
"""

import argparse
import asyncio
import socket
import tempfile
from pathlib import Path

import httpx
import uvicorn

from .api import create_app
from .mocks.a2a_agents import build_sum_agent, build_upper_agent
from .mocks.mcp_server import build_mcp_server
from .registry import Registry
from .router import Router

HOST = "127.0.0.1"


def _bind(port: int = 0) -> tuple[socket.socket, str]:
    """Bound before the app is built, because an agent card must carry its real URL."""
    sock = socket.socket()
    sock.bind((HOST, port))
    return sock, f"http://{HOST}:{sock.getsockname()[1]}/"


async def _serve(app, sock: socket.socket) -> tuple[uvicorn.Server, asyncio.Task]:
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        if task.done():
            task.result()
            raise RuntimeError("server stopped during startup")
        await asyncio.sleep(0.01)
    return server, task


async def main(port: int) -> None:
    api_sock, api_url = _bind(port)  # first: a taken port fails before anything starts
    # Fresh database each run: the mocks get new ports, and a name cannot move to another URL.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        registry = Registry(Path(tmp) / "mesh.db")
        mocks = []
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as http:  # no proxy for loopback
                for build in (build_upper_agent, build_sum_agent):
                    sock, url = _bind()
                    mocks.append(await _serve(build(url)[1], sock))
                    await registry.register(url, http)
                sock, url = _bind()
                mocks.append(await _serve(build_mcp_server().streamable_http_app(), sock))
                await registry.register_mcp(url + "mcp")

                app = create_app(Router(registry), http)
                server, task = await _serve(app, api_sock)
                names = ", ".join(e.name for e in registry.entries())
                print(f"registered: {names}\ndashboard: {api_url}  (Ctrl+C to stop)", flush=True)
                await task
        finally:
            for server, task in mocks:
                server.should_exit = True
            await asyncio.gather(*(task for _, task in mocks), return_exceptions=True)
            registry.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    try:
        asyncio.run(main(parser.parse_args().port))
    except KeyboardInterrupt:
        pass

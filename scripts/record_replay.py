"""Record web/replay.json: the demo's real answers to its example tasks, for the hosted static copy.

    uv run python scripts/record_replay.py

Each task runs on a fresh mesh (new database, new mock agents), so its agent list shows the
reliability after that one task. The hosted page replays these; it cannot rank new text.
"""

import asyncio
import json
import tempfile
from pathlib import Path

import httpx

from agentmesh.api import create_app
from agentmesh.demo import _bind, _serve
from agentmesh.mocks.a2a_agents import build_sum_agent, build_upper_agent
from agentmesh.mocks.mcp_server import build_mcp_server
from agentmesh.registry import Registry
from agentmesh.router import Router

TASKS = [
    "make this sentence uppercase",
    "add up 4, 9 and 12",
    "4 9 12",
    "what is 4 plus 9 plus 12",
    "count the words in this sentence",
    "reverse the word stressed",
]
OUT = Path(__file__).resolve().parents[1] / "web" / "replay.json"


async def record(task: str) -> dict:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        registry = Registry(Path(tmp) / "mesh.db")
        mocks = []
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
                for build in (build_upper_agent, build_sum_agent):
                    sock, url = _bind()
                    mocks.append(await _serve(build(url)[1], sock))
                    await registry.register(url, http)
                sock, url = _bind()
                mocks.append(await _serve(build_mcp_server().streamable_http_app(), sock))
                await registry.register_mcp(url + "mcp")
                app = create_app(Router(registry), http)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as api:
                    before = (await api.get("/api/agents")).json()
                    trace = (await api.post("/api/tasks", json={"task": task})).json()
                    agents = (await api.get("/api/agents")).json()
                for agent in before + agents:
                    agent["url"] = "(local mock)"  # random loopback ports mean nothing on a hosted page
                return {"trace": trace, "before": before, "after": agents}
        finally:
            for server, _ in mocks:
                server.should_exit = True
            await asyncio.gather(*(job for _, job in mocks), return_exceptions=True)
            registry.close()


async def main() -> None:
    runs = {task: await record(task) for task in TASKS}
    OUT.write_text(json.dumps(runs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for task, run in runs.items():
        print(f"{task!r} -> {run['trace']['agent_name']} ({'ok' if run['trace']['success'] else 'FAILED'}): {run['trace']['reply']!r}")


if __name__ == "__main__":
    asyncio.run(main())

import asyncio

import httpx
from test_registry import SUM, client

from agentmesh.api import MAX_TASK, create_app
from agentmesh.registry import Registry
from agentmesh.router import Router


def test_routes_and_trust_boundary(tmp_path):
    async def run():
        registry = Registry(tmp_path / "mesh.db")
        async with client() as agents_http:
            app = create_app(Router(registry), agents_http)
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as web:
                empty = await web.post("/api/tasks", json={"task": "2 3"})
                assert empty.status_code == 409 and "no agents" in empty.json()["detail"]
                assert (await web.get("/api/agents")).json() == []

                adder = await registry.register(SUM, agents_http)
                done = (await web.post("/api/tasks", json={"task": " 2 3 37 "})).json()
                assert (done["task"], done["success"], done["reply"]) == ("2 3 37", True, "42")
                assert done["candidates"][0]["agent_id"] == adder.id
                [agent] = (await web.get("/api/agents")).json()
                assert agent["name"] == "sum-agent" and agent["reliability"] == 2 / 3
                assert (await web.get("/api/traces")).json() == [done]

                page = await web.get("/")
                assert page.status_code == 200 and "dispatch board" in page.text
                assert page.headers["content-security-policy"].startswith("default-src 'self'")
                for path in ("/app.js", "/style.css", "/scene.js", "/vendor/three.module.js", "/vendor/three.core.js"):
                    asset = await web.get(path)
                    assert asset.status_code == 200
                    # Browsers refuse a module script served with any other type.
                    assert not path.endswith(".js") or "javascript" in asset.headers["content-type"]

                for host in ("evil.example", "127.0.0.1.evil.example"):
                    for path in ("/", "/api/traces"):
                        assert (await web.get(path, headers={"Host": host})).status_code == 400
                for headers in ({}, {"Content-Type": "text/plain"}):
                    refused = await web.post("/api/tasks", content='{"task": "2"}', headers=headers)
                    assert refused.status_code == 415
                for body in ({"task": "x" * (MAX_TASK + 1)}, {"task": "   "}, {"task": 5}, {}):
                    assert (await web.post("/api/tasks", json=body)).status_code == 422
                huge = await web.post("/api/tasks", json={"task": "x" * 100_000})
                assert huge.status_code == 413
                preflight = await web.options("/api/tasks", headers={"Origin": "http://evil.example"})
                assert "access-control-allow-origin" not in preflight.headers
                assert len((await web.get("/api/traces")).json()) == 1  # no refused request reached an agent
        registry.close()

    asyncio.run(run())


def test_web_never_parses_untrusted_html():
    from agentmesh.api import WEB_DIR

    for name in ("app.js", "scene.js"):
        script = (WEB_DIR / name).read_text(encoding="utf-8")
        assert not any(sink in script for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"))

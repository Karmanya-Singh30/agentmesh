import asyncio
import json

import httpx
import pytest
from a2a.types import AgentCard, AgentSkill
from google.protobuf import json_format

from agentmesh.adapters import a2a
from agentmesh.mocks.a2a_agents import _build, build_sum_agent, build_upper_agent
from agentmesh.registry import MAX_CARD, MAX_RESULT, RegistrationError, Registry

UPPER = "http://127.0.0.1:8001/"
SUM = "http://127.0.0.1:8002/"
OTHER = "http://127.0.0.1:8003/"


def _no_network(request):
    raise AssertionError(f"unexpected request to {request.url}")


def client(other_card_url: str = OTHER, other_build=build_upper_agent) -> httpx.AsyncClient:
    """Upper on :8001, sum on :8002, a third agent on :8003; anything else fails the test."""
    apps = {
        UPPER: build_upper_agent(UPPER)[1],
        SUM: build_sum_agent(SUM)[1],
        OTHER: other_build(other_card_url)[1],
    }
    return httpx.AsyncClient(
        transport=httpx.MockTransport(_no_network),
        mounts={url.rstrip("/"): httpx.ASGITransport(app=app) for url, app in apps.items()},
    )


@pytest.fixture
def registry(tmp_path):
    registry = Registry(tmp_path / "mesh.db")
    yield registry
    registry.close()


def test_register_persist_and_call(tmp_path):
    async def run():
        async with client() as http:
            first = Registry(tmp_path / "mesh.db")
            upper = await first.register(UPPER, http)
            await first.register(SUM, http)
            first.close()

            second = Registry(tmp_path / "mesh.db")
            entries = {e.name: e for e in second.entries()}
            assert entries["upper-agent"] == upper
            assert upper.description == "Returns the input text in upper case."
            stored = json_format.Parse(upper.card_json, AgentCard())
            assert stored == build_upper_agent(UPPER)[0]
            assert json.loads(upper.card_json)["skills"][0]["tags"] == ["text"]

            for name, text, expected in [
                ("upper-agent", "hello mesh", "HELLO MESH"),
                ("sum-agent", "2 3 37", "42"),
            ]:
                result = await second.call(entries[name], text, http)
                assert (result.success, result.text) == (True, expected)
                assert result.latency_ms > 0

            bad = await second.call(entries["sum-agent"], "abc", http)
            assert not bad.success
            assert "abc" in bad.text
            second.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/",
        "http://localhost@evil.example/",
        "http://localhost.evil.example/",
        "http://local\thost/",  # urlsplit drops the tab; httpx refuses it
        "ftp://localhost/",
        "http://[::1/",
    ],
)
def test_rejects_non_local_url(registry, url):
    async def run():
        async with client() as http:
            await registry.register(url, http)

    with pytest.raises(RegistrationError):
        asyncio.run(run())
    assert registry.entries() == []


def test_rejects_external_interface_url(registry):
    async def run():
        async with client(other_card_url="http://evil.example/") as http:
            await registry.register(OTHER, http)

    with pytest.raises(RegistrationError, match="evil.example"):
        asyncio.run(run())
    assert registry.entries() == []


def test_duplicate_name_is_not_overwritten_and_refresh_keeps_id(registry):
    async def run():
        async with client() as http:
            original = await registry.register(UPPER, http)
            with pytest.raises(RegistrationError, match="different URL"):
                await registry.register(OTHER, http)
            assert registry.entries() == [original]
            refreshed = await registry.register(UPPER, http)
            assert refreshed.id == original.id
            changed = registry.add("a2a", UPPER, original.name, "changed", original.card_json)
            assert (changed.id, changed.description) == (original.id, "changed")

    asyncio.run(run())


@pytest.mark.parametrize(
    ("name", "description"),
    [("", "d"), ("n", ""), (" ", "d"), ("n", "x" * 2001)],
)
def test_rejects_bad_card_text(registry, name, description):
    with pytest.raises(RegistrationError):
        registry.add("a2a", UPPER, name, description, "{}")
    assert registry.entries() == []


def _task(state):
    def handler(request):
        task = {"id": "t", "contextId": "c", "status": {"state": state}}
        body = {"jsonrpc": "2.0", "id": json.loads(request.content)["id"], "result": {"task": task}}
        return httpx.Response(200, json=body)

    return handler


def _timeout(request):
    raise httpx.ReadTimeout("too slow", request=request)


@pytest.mark.parametrize(
    ("handler", "expected"),
    [
        (_task("TASK_STATE_COMPLETED"), True),
        (_task("TASK_STATE_FAILED"), False),
        (_task("TASK_STATE_REJECTED"), False),
        (_task("TASK_STATE_INPUT_REQUIRED"), False),
        (lambda request: httpx.Response(500), False),
        (lambda request: httpx.Response(200, text="not json"), False),
        (_timeout, False),
    ],
)
def test_call_outcomes(registry, handler, expected):
    card = build_upper_agent(UPPER)[0]
    entry = registry.add(
        "a2a", UPPER, card.name, card.description, json_format.MessageToJson(card)
    )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await registry.call(entry, "x", http)

    assert asyncio.run(run()).success is expected


def _agent(reply):
    return lambda url: _build("odd-agent", url, AgentSkill(id="odd", name="Odd", description="Odd.", tags=["x"]), reply)


def test_a2a_reply_is_capped_and_traces_are_limited(registry):
    async def run():
        async with client(other_build=_agent(lambda text: "A" * (MAX_RESULT + 1))) as http:
            entry = await registry.register(OTHER, http)
            result = await registry.call(entry, "hi", http)
            assert result.success and len(result.text) == MAX_RESULT
        for i in range(3):
            registry.add_trace({"i": i})
        assert registry.traces(2) == [{"i": 1}, {"i": 2}]

    asyncio.run(run())


def test_a2a_call_has_an_overall_deadline(registry, monkeypatch):
    async def run():
        async with client() as http:
            entry = await registry.register(UPPER, http)

        async def stall(request):
            await asyncio.sleep(5)

        monkeypatch.setattr(a2a, "DEADLINE", 0.05)
        async with httpx.AsyncClient(transport=httpx.MockTransport(stall)) as http:
            result = await registry.call(entry, "hi", http)
        assert not result.success and "TimeoutError" in result.text and result.latency_ms < 2000

    asyncio.run(run())


def test_renamed_agent_keeps_one_row_and_its_id(registry):
    old = registry.add("a2a", UPPER, "before", "d", "{}")
    new = registry.add("a2a", UPPER, "after", "d", "{}")
    assert new.id == old.id and [e.name for e in registry.entries()] == ["after"]
    registry.add("a2a", SUM, "taken", "d", "{}")
    with pytest.raises(RegistrationError, match="different URL"):
        registry.add("a2a", UPPER, "taken", "d", "{}")
    assert sorted(e.name for e in registry.entries()) == ["after", "taken"]


def test_oversized_card_is_refused(registry):
    with pytest.raises(RegistrationError, match="card over"):
        registry.add("a2a", UPPER, "big", "d", "x" * (MAX_CARD + 1))
    assert registry.entries() == []

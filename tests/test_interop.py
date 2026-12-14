import asyncio

import httpx
import pytest
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import get_stream_response_text, new_text_message
from a2a.types import Role, SendMessageRequest
from a2a.utils.constants import PROTOCOL_VERSION_CURRENT, VERSION_HEADER
from mcp.client.client import Client
from mcp_types.version import LATEST_HANDSHAKE_VERSION, LATEST_PROTOCOL_VERSION

from agentmesh.mocks.a2a_agents import build_sum_agent, build_upper_agent
from agentmesh.mocks.mcp_server import build_mcp_server


async def a2a_round_trip(build, text):
    """Fetch the card, send one message; return (card, reply text, version headers sent)."""
    card, app = build()
    url = card.supported_interfaces[0].url
    sent_versions = []

    async def record(request):
        if request.method == "POST":
            sent_versions.append(request.headers.get(VERSION_HEADER))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=url,
        event_hooks={"request": [record]},
    ) as http:
        fetched = await A2ACardResolver(http, url).get_agent_card()
        client = await create_client(fetched, ClientConfig(streaming=False, httpx_client=http))
        request = SendMessageRequest(message=new_text_message(text, role=Role.ROLE_USER))
        replies = [get_stream_response_text(r) async for r in client.send_message(request)]
    return fetched, replies, sent_versions


@pytest.mark.parametrize(
    ("build", "name", "skill", "text", "expected"),
    [
        (build_upper_agent, "upper-agent", "uppercase", "hello mesh", "HELLO MESH"),
        (build_sum_agent, "sum-agent", "sum-integers", "2 3 37", "42"),
    ],
)
def test_a2a_round_trip(build, name, skill, text, expected):
    card, replies, _ = asyncio.run(a2a_round_trip(build, text))
    assert card.name == name
    assert [s.id for s in card.skills] == [skill]
    assert replies == [expected]


def test_a2a_protocol_version():
    card, _, sent_versions = asyncio.run(a2a_round_trip(build_upper_agent, "x"))
    assert PROTOCOL_VERSION_CURRENT == "1.0"
    assert card.supported_interfaces[0].protocol_version == "1.0"
    assert sent_versions == ["1.0"]


def test_mcp_round_trip():
    async def run():
        async with Client(build_mcp_server()) as client:
            tools = await client.list_tools()
            assert sorted(t.name for t in tools.tools) == ["reverse", "word_count"]
            count = await client.call_tool("word_count", {"text": "one two three"})
            assert not count.is_error
            assert count.structured_content == {"result": 3}
            reversed_ = await client.call_tool("reverse", {"text": "mesh"})
            assert reversed_.content[0].text == "hsem"

    asyncio.run(run())


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("auto", "2026-07-28"), ("legacy", "2025-11-25")],
)
def test_mcp_protocol_version(mode, expected):
    async def run():
        async with Client(build_mcp_server(), mode=mode) as client:
            return client.protocol_version

    assert LATEST_PROTOCOL_VERSION == "2026-07-28"
    assert LATEST_HANDSHAKE_VERSION == "2025-11-25"
    assert asyncio.run(run()) == expected

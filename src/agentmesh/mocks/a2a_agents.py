"""Two deterministic mock A2A agents (JSON-RPC binding): upper-case text and sum integers."""

import re
from collections.abc import Callable

from a2a.helpers import new_text_message
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from a2a.utils.constants import PROTOCOL_VERSION_CURRENT, TransportProtocol
from starlette.applications import Starlette


class _ReplyExecutor(AgentExecutor):
    def __init__(self, reply: Callable[[str], str]) -> None:
        self._reply = reply

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        text = self._reply(context.get_user_input())
        await event_queue.enqueue_event(new_text_message(text, context_id=context.context_id))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise NotImplementedError("mock agents reply immediately; nothing to cancel")


def _build(
    name: str, url: str, skill: AgentSkill, reply: Callable[[str], str]
) -> tuple[AgentCard, Starlette]:
    card = AgentCard(
        name=name,
        description=skill.description,
        version="0.1.0",
        supported_interfaces=[
            AgentInterface(
                url=url,
                protocol_binding=TransportProtocol.JSONRPC,
                protocol_version=PROTOCOL_VERSION_CURRENT,
            )
        ],
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[skill],
    )
    handler = DefaultRequestHandler(_ReplyExecutor(reply), InMemoryTaskStore(), card)
    routes = create_agent_card_routes(card) + create_jsonrpc_routes(handler, "/")
    return card, Starlette(routes=routes)


def build_upper_agent(url: str = "http://upper.test/") -> tuple[AgentCard, Starlette]:
    skill = AgentSkill(
        id="uppercase",
        name="Uppercase text",
        description="Returns the input text in upper case.",
        tags=["text"],
    )
    return _build("upper-agent", url, skill, str.upper)


def build_sum_agent(url: str = "http://sum.test/") -> tuple[AgentCard, Starlette]:
    skill = AgentSkill(
        id="sum-integers",
        name="Sum integers",
        description="Adds up the integers in the text.",
        tags=["math"],
    )
    return _build("sum-agent", url, skill, _sum)


def _sum(text: str) -> str:
    # shortcut: whole numbers only ("3.5" reads as 3 and 5); parse decimals if a task needs them.
    numbers = re.findall(r"-?\d+", text)
    if not numbers:
        raise ValueError(f"no integers in {text!r}")  # an empty sum would pass as a success
    return str(sum(map(int, numbers)))

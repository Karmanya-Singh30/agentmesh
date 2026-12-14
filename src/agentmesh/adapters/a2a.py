"""A2A adapter: fetch an agent card, send one text message."""

from time import perf_counter

import anyio
import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import get_message_text, get_stream_response_text, new_text_message
from a2a.types import AgentCard, Role, SendMessageRequest, TaskState
from google.protobuf import json_format

from agentmesh.registry import (
    DEADLINE,
    MAX_RESULT,
    CallResult,
    Entry,
    RegistrationError,
    require_local_url,
)


def _check_card(card: AgentCard) -> None:
    # The client sends to the card's URLs, not to the URL the card came from.
    if not card.supported_interfaces:
        raise RegistrationError("card has no supported interfaces")
    for interface in card.supported_interfaces:
        require_local_url(interface.url)


async def fetch_card(base_url: str, http: httpx.AsyncClient) -> AgentCard:
    require_local_url(base_url)
    card = await A2ACardResolver(http, base_url).get_agent_card()
    _check_card(card)
    return card


async def call(entry: Entry, text: str, http: httpx.AsyncClient) -> CallResult:
    start = perf_counter()
    try:
        card = json_format.Parse(entry.card_json, AgentCard())
        _check_card(card)
        client = await create_client(card, ClientConfig(streaming=False, httpx_client=http))
        request = SendMessageRequest(message=new_text_message(text, role=Role.ROLE_USER))
        with anyio.fail_after(DEADLINE):
            [response] = [r async for r in client.send_message(request)]
        success, reply = True, get_stream_response_text(response)
        if response.HasField("task"):
            status = response.task.status
            # Only a finished task counts; canceled, input-required etc. gave no answer.
            success = status.state == TaskState.TASK_STATE_COMPLETED
            reply = reply or get_message_text(status.message)
    except Exception as error:  # trust boundary: whatever the agent does is a failed call
        success, reply = False, f"{type(error).__name__}: {error}"
    return CallResult(success, reply[:MAX_RESULT], (perf_counter() - start) * 1000)

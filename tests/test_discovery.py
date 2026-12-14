from a2a.types import AgentCard, AgentSkill
from google.protobuf import json_format

from agentmesh.bench.harness import AgentCard as BenchCard
from agentmesh.discovery import SemanticRanker, discover
from agentmesh.registry import Registry

AGENTS = [
    BenchCard("w", "Weather", "Forecasts rain, wind and temperature for any city."),
    BenchCard("t", "Tax", "Prepares income tax returns and finds deductions."),
    BenchCard("r", "Recipes", "Suggests dinner recipes from the ingredients you have."),
]


def test_obvious_query_ranks_the_obvious_agent():
    ranked = discover("will I need an umbrella tomorrow in Pune?", AGENTS, top_k=2)
    assert len(ranked) == 2
    assert ranked[0][0] is AGENTS[0]
    assert ranked[0][1] >= ranked[1][1]


def test_every_agent_is_scored_once():
    scores = SemanticRanker(AGENTS).rank("help me cook something")
    assert sorted(a for a, _ in scores) == ["r", "t", "w"]
    assert all(type(s) is float for _, s in scores)


def test_registry_entries_are_ranked_by_their_skills(tmp_path):
    registry = Registry(tmp_path / "r.db")
    for port, name, skill in [
        (8001, "Helper A", AgentSkill(id="s", name="Invoices", description="Creates invoices.", tags=["billing"])),
        (8002, "Helper B", AgentSkill(id="s", name="Flights", description="Books plane tickets.", tags=["travel"])),
    ]:
        card = AgentCard(name=name, description="A general helper.", skills=[skill])
        registry.add("a2a", f"http://127.0.0.1:{port}", name, card.description, json_format.MessageToJson(card))
    entries = registry.entries()
    registry.close()
    assert discover("I want to fly to Delhi next week", entries)[0][0].name == "Helper B"
    assert discover("send my client a bill", entries)[0][0].name == "Helper A"


def test_empty_registry_returns_nothing():
    assert discover("anything", []) == []

from types import SimpleNamespace
import asyncio

import pytest
from test_registry import SUM, UPPER, client

from agentmesh import discovery
from agentmesh.bench.harness import AgentCard, Candidate
from agentmesh.registry import Registry
from agentmesh.router import Router
from agentmesh.trust import TrustAware


def test_failures_lower_reliability_and_discount_recovers_it():
    trust = TrustAware(0)
    assert trust.reliability("a") == 0.5
    for _ in range(5):
        trust.update("a", False)
    low = trust.reliability("a")
    assert low < 0.2
    for _ in range(100):
        trust.update("b", True)  # "a" is not called; only its discount acts
    assert low < trust.reliability("a") < 0.5 < trust.reliability("b")


def test_update_discounts_before_adding():
    trust = TrustAware(0)
    trust.update("a", True)
    trust.update("a", False)
    assert trust.evidence["a"] == pytest.approx((1.99, 2.0))


def test_same_seed_same_choices():
    candidates = [Candidate(AgentCard(i, i, i), s) for i, s in [("a", 0.8), ("b", 0.79), ("c", 0.78), ("d", 0.77)]]

    def choices(seed):
        trust, out = TrustAware(seed), []
        for step in range(50):
            out.append(trust.choose("q", candidates))
            trust.update(out[-1], step % 3 == 0)
        return out

    assert choices(1) == choices(1) != choices(2)
    assert "d" not in choices(1)  # outside the top 3


def test_negative_scores_clamp_to_the_best_ranked():
    candidates = [Candidate(AgentCard(i, i, i), s) for i, s in [("a", -0.1), ("b", -0.2)]]
    assert TrustAware(0).choose("q", candidates) == "a"


def test_route_record_fail_and_reopen(tmp_path):
    async def run():
        async with client() as http:
            registry = Registry(tmp_path / "mesh.db")
            router = Router(registry)
            with pytest.raises(LookupError, match="no agents registered"):
                await router.route("hello", http)

            adder = await registry.register(SUM, http)
            bad = await router.route("abc", http)  # the only candidate
            assert (bad["agent_id"], bad["success"]) == (adder.id, False)
            assert "abc" in bad["reply"] and bad["latency_ms"] > 0 and bad["timestamp"]
            assert bad["candidates"][0]["reliability"] == 0.5
            assert router.reliability() == {adder.id: 1 / 3}
            registry.close()

            registry = Registry(tmp_path / "mesh.db")  # the lowered reliability survives a reopen
            router = Router(registry)
            assert router.reliability() == {adder.id: 1 / 3}
            assert router.traces() == [bad]

            upper = await registry.register(UPPER, http)  # entries changed: must be ranked too
            good = await router.route("2 3 37", http)
            assert {c["agent_id"] for c in good["candidates"]} == {adder.id, upper.id}
            assert good["success"]
            assert good["reply"] == ("42" if good["agent_id"] == adder.id else "2 3 37")

            traces, reliability = router.traces(), router.reliability()
            assert traces == [bad, good]
            registry.close()

            reopened = Registry(tmp_path / "mesh.db")
            again = Router(reopened)
            assert again.traces() == traces
            assert again.reliability() == reliability
            reopened.close()

    asyncio.run(run())


def test_choice_follows_the_evidence():
    candidates = [Candidate(AgentCard(i, i, i), 0.8) for i in ("a", "b")]
    trust = TrustAware(0)
    for _ in range(20):
        trust.update("a", False)
    assert sum(trust.choose("q", candidates) == "b" for _ in range(100)) > 90


def test_query_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(discovery, "MAX_QUERIES", 2)
    ranker = discovery.SemanticRanker([SimpleNamespace(id="a", name="adder", description="adds numbers")])
    for query in ("one", "two", "three"):
        ranker.rank(query)
    assert list(ranker._queries) == ["two", "three"]


def test_best_match_is_called_and_the_adder_reads_sentences(tmp_path):
    async def run():
        async with client() as http:
            registry = Registry(tmp_path / "mesh.db")
            router = Router(registry)
            adder = await registry.register(SUM, http)
            await registry.register(UPPER, http)
            for task in ("4 9 12", "add up 4, 9 and 12") * 3:  # repeated: the choice must not drift
                trace = await router.route(task, http)
                assert (trace["agent_id"], trace["reply"]) == (adder.id, "25")
            registry.close()

    asyncio.run(run())

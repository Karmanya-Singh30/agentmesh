import os
import subprocess
import sys
from collections import Counter

import pytest

from agentmesh.bench.harness import World, load, query_stream, rank_all, run, run_once
from agentmesh.bench.plugins import RANKERS, ROUTING_RANKER, STRATEGIES

DATA = load()


def test_data_shape():
    per_capability = Counter(DATA.capability.values())
    assert len(per_capability) >= 6 and min(per_capability.values()) >= 3
    assert len(DATA.queries) >= 100
    assert len({q["text"] for q in DATA.queries}) == len(DATA.queries)
    assert {q["capability"] for q in DATA.queries} == set(per_capability)


def test_cli_is_deterministic_across_processes():
    def table(hash_seed):
        out = subprocess.run(
            [sys.executable, "-m", "agentmesh.bench", "--seeds", "2"],
            capture_output=True, text=True, check=True, env={**os.environ, "PYTHONHASHSEED": hash_seed},
        ).stdout.splitlines()
        return [line for line in out if not line.startswith("wall-clock")]

    first = table("1")
    assert any(line.startswith("recovering") for line in first)
    assert first == table("2")


@pytest.mark.parametrize("scenario", DATA.scenarios)
def test_same_step_same_outcome_across_strategies(scenario):
    ranked = rank_all(DATA, RANKERS[ROUTING_RANKER](DATA.agents), 0)
    seen, shared = {}, 0
    for factory in [*STRATEGIES.values(), None]:
        for agent_id, step, success, latency, _ in run_once(DATA, ranked, 0, scenario, factory):
            shared += (agent_id, step) in seen
            assert seen.setdefault((agent_id, step), (success, latency)) == (success, latency)
    assert shared > 100


@pytest.mark.parametrize("scenario", DATA.scenarios)
def test_oracle_picks_the_best_true_p_at_every_step(scenario):
    ranked = rank_all(DATA, RANKERS[ROUTING_RANKER](DATA.agents), 0)
    world = World(DATA, 0, scenario)
    for step, (agent_id, seen_at, *_) in enumerate(run_once(DATA, ranked, 0, scenario, None)):
        world.step = seen_at
        capability = DATA.capability[agent_id]
        assert seen_at == step
        assert all(world.true_p(agent_id) >= world.true_p(a) for a, c in DATA.capability.items() if c == capability)
    labels = [q["capability"] for q in query_stream(DATA, 0, scenario)]
    assert [DATA.capability[t[0]] for t in run_once(DATA, ranked, 0, scenario, None)] == labels


@pytest.fixture(scope="module")
def routing():
    return run(DATA, RANKERS, ROUTING_RANKER, STRATEGIES, seeds=3)[1]


@pytest.mark.parametrize("scenario", DATA.scenarios)
def test_oracle_is_at_least_as_good(routing, scenario):
    rows = {name: success for name, ((success, _), _) in routing[scenario].items()}
    assert all(rows["oracle"] >= value for value in rows.values())


def test_ties_are_shuffled_by_seed():
    class AllTied:
        def rank(self, query):
            return [(a.id, 0.0) for a in DATA.agents]

    firsts = {c[0].agent.id for c in rank_all(DATA, AllTied(), 0).values()}
    assert len(firsts) > len(DATA.agents) / 2
    text = DATA.queries[0]["text"]
    orders = {tuple(c.agent.id for c in rank_all(DATA, AllTied(), s)[text]) for s in range(3)}
    assert len(orders) == 3


def test_lookalike_assigns_profiles_by_capability():
    stable, mediocre = DATA.profiles["stable"], DATA.profiles["mediocre"]
    pairs = [
        ("translation", "language-detection"), ("summarization", "keyword-extraction"),
        ("grammar-correction", "tone-rewriting"), ("code-review", "bug-fixing"),
        ("meeting-scheduling", "reminders"),
    ]
    for seed in range(3):
        world = World(DATA, seed, "lookalike")
        for first, second in pairs:
            for agent_id, capability in DATA.capability.items():
                if capability in (first, second):
                    assert world.profile[agent_id] == (stable if capability == first else mediocre)
    assert {c for pair in pairs for c in pair} == set(DATA.capability.values())

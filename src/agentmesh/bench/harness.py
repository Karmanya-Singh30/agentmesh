"""Data loading, the deterministic world, the run loop and the metrics."""

import hashlib
import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol, Sequence

DATA = Path(__file__).resolve().parents[3] / "data"


def stable_hash(*parts) -> int:
    """64-bit hash that is the same in every process (unlike hash())."""
    return int.from_bytes(hashlib.sha256(json.dumps(parts).encode()).digest()[:8], "big")


def uniform(*parts) -> float:
    """A draw in [0, 1) fully determined by parts."""
    return stable_hash(*parts) / 2**64


@dataclass(frozen=True)
class AgentCard:
    """What rankers and strategies may know about an agent: no capability, no profile."""

    id: str
    name: str
    description: str


@dataclass(frozen=True)
class Candidate:
    agent: AgentCard
    score: float


class Ranker(Protocol):
    def rank(self, query: str) -> list[tuple[str, float]]:
        """(agent_id, score) for every agent; higher is better. Order and ties do not matter."""


class Strategy(Protocol):
    def choose(self, query: str, candidates: Sequence[Candidate]) -> str:
        """Return the id of one of the candidates (all agents, best ranked first)."""

    def update(self, agent_id: str, success: bool, latency_ms: float) -> None:
        """Feedback for the call just made. success is the call's, not the capability's."""


RankerFactory = Callable[[Sequence[AgentCard]], Ranker]
StrategyFactory = Callable[[int], Strategy]  # seed -> fresh instance


@dataclass(frozen=True)
class Dataset:
    agents: tuple[AgentCard, ...]
    capability: dict[str, str]  # agent id -> capability
    queries: tuple[dict, ...]  # {id, capability, text}
    profiles: dict[str, dict]
    scenarios: dict[str, list[str] | dict[str, str]]  # per sibling slot, or per capability
    steps: int


def load(data_dir: Path = DATA) -> Dataset:
    def read(name):
        return (data_dir / name).read_text(encoding="utf-8")

    pool = json.loads(read("pool.json"))["agents"]
    config = json.loads(read("scenarios.json"))
    return Dataset(
        agents=tuple(AgentCard(a["id"], a["name"], a["description"]) for a in pool),
        capability={a["id"]: a["capability"] for a in pool},
        queries=tuple(json.loads(line) for line in read("queries.jsonl").splitlines() if line),
        profiles=config["profiles"],
        scenarios=config["scenarios"],
        steps=config["steps_per_seed"],
    )


class World:
    """One run's simulated agents.

    What an agent does at a step depends only on (seed, scenario, agent, step), never on who called it before.
    """

    def __init__(self, data: Dataset, seed: int, scenario: str):
        self.seed, self.scenario = seed, scenario
        self.step = 0  # set by the run loop
        self.profile = {}
        spec = data.scenarios[scenario]
        for cap in sorted(set(data.capability.values())):
            mix = [spec[cap]] if isinstance(spec, dict) else spec
            siblings = [a for a, c in data.capability.items() if c == cap]
            # Which sibling gets which profile is shuffled per seed, so wording cannot predict reliability.
            siblings.sort(key=lambda a: stable_hash("slot", seed, scenario, a))
            for i, agent_id in enumerate(siblings):
                self.profile[agent_id] = data.profiles[mix[i % len(mix)]]

    def _phase(self, agent_id: str) -> tuple[float, float]:
        """(success probability, base latency) of the agent at the current step."""
        p = self.profile[agent_id]
        if "switch_at" in p and self.step >= p["switch_at"]:
            return p["then_p"], p.get("then_latency_ms", p["latency_ms"])
        return p["p"], p["latency_ms"]

    def true_p(self, agent_id: str) -> float:
        return self._phase(agent_id)[0]

    def call(self, agent_id: str) -> tuple[bool, float]:
        prob, base = self._phase(agent_id)
        key = (self.seed, self.scenario, agent_id, self.step)
        return uniform("ok", *key) < prob, base * (0.8 + 0.4 * uniform("latency", *key))


class Oracle:
    """Privileged upper bound: sees the label and each agent's success probability at the current step.

    Choices do not change the world, so picking the best right-capability agent at every step is
    optimal for task success in expectation (a single run can still beat it by luck).
    """

    def __init__(self, data: Dataset, world: World):
        self.label = {q["text"]: q["capability"] for q in data.queries}
        self.capability, self.world = data.capability, world

    def choose(self, query, candidates):
        want = self.label[query]
        # max() keeps the first of equals, i.e. the best ranked.
        return max(
            candidates,
            key=lambda c: self.world.true_p(c.agent.id) if self.capability[c.agent.id] == want else -1.0,
        ).agent.id

    def update(self, agent_id, success, latency_ms):
        pass


def rank_all(data: Dataset, ranker: Ranker, seed: int) -> dict[str, list[Candidate]]:
    """Candidates per query text, with ties broken by a seeded shuffle."""
    cards = {a.id: a for a in data.agents}
    ranked = {}
    for q in data.queries:
        text = q["text"]
        scores = ranker.rank(text)
        if sorted(a for a, _ in scores) != sorted(cards):
            raise ValueError("ranker must score every agent exactly once")
        scores = sorted(scores, key=lambda s: (-s[1], stable_hash("tie", seed, text, s[0])))
        ranked[text] = [Candidate(cards[a], score) for a, score in scores]
    return ranked


def query_stream(data: Dataset, seed: int, scenario: str) -> list[dict]:
    """Balanced passes over all queries, each pass in a seeded order, data.steps long."""
    stream, i = [], 0
    while len(stream) < data.steps:
        stream += sorted(data.queries, key=lambda q: stable_hash("query", seed, scenario, i, q["id"]))
        i += 1
    return stream[: data.steps]


def run_once(data, ranked, seed, scenario, strategy_factory: StrategyFactory | None):
    """One (seed, scenario, strategy) run. factory None means the oracle.

    Returns a list of (agent_id, step, call success, latency_ms, task success).
    """
    world = World(data, seed, scenario)
    strategy = Oracle(data, world) if strategy_factory is None else strategy_factory(seed)
    trace = []
    for step, q in enumerate(query_stream(data, seed, scenario)):
        world.step = step
        candidates = ranked[q["text"]]
        agent_id = strategy.choose(q["text"], list(candidates))
        success, latency = world.call(agent_id)
        strategy.update(agent_id, success, latency)
        trace.append((agent_id, step, success, latency, success and data.capability[agent_id] == q["capability"]))
    return trace


def discovery(data: Dataset, ranked: dict[str, list[Candidate]]) -> tuple[float, float]:
    """(top-1 accuracy, MRR); relevant means any agent with the query's capability."""
    firsts = [
        next(i for i, c in enumerate(ranked[q["text"]], 1) if data.capability[c.agent.id] == q["capability"])
        for q in data.queries
    ]
    return statistics.mean(f == 1 for f in firsts), statistics.mean(1 / f for f in firsts)


def mean_std(values) -> tuple[float, float]:
    return statistics.mean(values), statistics.stdev(values) if len(values) > 1 else 0.0


def run(data, rankers: dict[str, RankerFactory], routing_ranker: str,
        strategies: dict[str, StrategyFactory], seeds: int):
    """Returns (discovery, routing):

    discovery[ranker] = ((top1 mean, std), (mrr mean, std))
    routing[scenario][strategy] = ((success mean, std), (latency ms mean, std))
    """
    built = {name: factory(data.agents) for name, factory in rankers.items()}
    ranked = {name: [rank_all(data, r, s) for s in range(seeds)] for name, r in built.items()}
    found = {}
    for name, per_seed in ranked.items():
        top1, mrr = zip(*(discovery(data, r) for r in per_seed))
        found[name] = (mean_std(top1), mean_std(mrr))
    routing = {}
    for scenario in data.scenarios:
        routing[scenario] = {}
        for name, factory in {**strategies, "oracle": None}.items():
            traces = [run_once(data, ranked[routing_ranker][s], s, scenario, factory) for s in range(seeds)]
            routing[scenario][name] = (
                mean_std([statistics.mean(t[4] for t in trace) for trace in traces]),
                mean_std([statistics.mean(t[3] for t in trace) for trace in traces]),
            )
    return found, routing


def paired(data, ranker: Ranker, strategies: dict[str, StrategyFactory], seeds: int):
    """scenario -> (mean diff, standard error, seeds lower, right-capability by strategy, call success by strategy).

    The diff is trust-aware minus top1 task success on the same seed.
    """
    ranked = [rank_all(data, ranker, s) for s in range(seeds)]
    label = {q["text"]: q["capability"] for q in data.queries}
    rows = {}
    for scenario in data.scenarios:
        ok, right, called = {}, {}, {}
        for name in ("trust-aware", "top1", "random-top3"):
            ok[name], right[name], called[name] = [], [], []
            for seed in range(seeds):
                trace = run_once(data, ranked[seed], seed, scenario, strategies[name])
                stream = query_stream(data, seed, scenario)
                ok[name].append(statistics.mean(t[4] for t in trace))
                called[name].append(statistics.mean(t[2] for t in trace))
                right[name].append(statistics.mean(data.capability[t[0]] == label[q["text"]] for t, q in zip(trace, stream)))
        diffs = [a - b for a, b in zip(ok["trust-aware"], ok["top1"])]
        mean, std = mean_std(diffs)
        rows[scenario] = (mean, std / seeds ** 0.5, sum(d < 0 for d in diffs),
                          {name: statistics.mean(v) for name, v in right.items()},
                          {name: statistics.mean(v) for name, v in called.items()})
    return rows

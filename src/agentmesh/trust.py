"""Trust-aware selection: semantic score times a Thompson sample of each agent's decayed success record.

The constants are pre-registered (.ceo/agentmesh-ledger.md); do not tune them against benchmark results.
"""

import random

from .bench.harness import stable_hash

TOP_K = 3
DISCOUNT = 0.99


class TrustAware:
    """A bench Strategy, also used by the router. Latency is not part of the policy."""

    def __init__(self, seed: int):
        self.evidence: dict[str, tuple[float, float]] = {}  # agent id -> (alpha, beta); unseen is (1, 1)
        self.rng = random.Random(stable_hash("trust-aware", seed))

    def reliability(self, agent_id: str) -> float:
        alpha, beta = self.evidence.get(agent_id, (1.0, 1.0))
        return alpha / (alpha + beta)

    def choose(self, query, candidates) -> str:
        """candidates must be best ranked first; equal utilities go to the better ranked."""
        return max(
            candidates[:TOP_K],
            key=lambda c: max(c.score, 0.0) * self.rng.betavariate(*self.evidence.get(c.agent.id, (1.0, 1.0))),
        ).agent.id

    def update(self, agent_id: str, success: bool, latency_ms: float = 0.0) -> None:
        for other, (alpha, beta) in self.evidence.items():
            self.evidence[other] = (1 + DISCOUNT * (alpha - 1), 1 + DISCOUNT * (beta - 1))
        alpha, beta = self.evidence.get(agent_id, (1.0, 1.0))
        self.evidence[agent_id] = (alpha + success, beta + (not success))

"""Route a plain-language task to the closest registered agent and record the outcome."""

from datetime import datetime, timezone

import httpx

from .bench.harness import Candidate
from .discovery import SemanticRanker
from .registry import Registry
from .trust import TOP_K, TrustAware


class Router:
    def __init__(self, registry: Registry):
        self.registry = registry
        self._trust = TrustAware(0)  # keeps each agent's record; it does not choose (docs/report.md)
        self._ranked_entries, self._ranker = None, None
        # Reliability is not stored: it is rebuilt by replaying the traces.
        for trace in registry.traces():
            self._trust.update(trace["agent_id"], trace["success"])

    async def route(self, task: str, http: httpx.AsyncClient) -> dict:
        """Call one agent for task and return the trace. A failed call is in the trace, not raised."""
        entries = self.registry.entries()
        if not entries:
            raise LookupError("no agents registered: register one before routing a task")
        if entries != self._ranked_entries:
            self._ranker, self._ranked_entries = SemanticRanker(entries), entries
        by_id = {e.id: e for e in entries}
        scores = sorted(self._ranker.rank(task), key=lambda s: -s[1])  # stable: ties keep registry order
        candidates = [Candidate(by_id[i], score) for i, score in scores[:TOP_K]]
        shown = [
            {"agent_id": c.agent.id, "name": c.agent.name, "score": c.score,
             "reliability": self._trust.reliability(c.agent.id)}  # as it was when choosing
            for c in candidates
        ]
        chosen = candidates[0].agent  # best match: it beat the trust-aware draw in every benchmark scenario
        result = await self.registry.call(chosen, task, http)
        trace = {
            "task": task,
            "candidates": shown,
            "agent_id": chosen.id,
            "agent_name": chosen.name,
            "success": result.success,
            "reply": result.text,  # untrusted agent output
            "latency_ms": result.latency_ms,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.registry.add_trace(trace)  # first, so memory never gets ahead of the database
        self._trust.update(chosen.id, result.success)
        return trace

    def traces(self, limit: int = -1) -> list[dict]:
        """The latest `limit` traces (all if negative), oldest first."""
        return self.registry.traces(limit)

    def reliability(self) -> dict[str, float]:
        """agent id -> alpha / (alpha + beta) for every registered agent."""
        return {e.id: self._trust.reliability(e.id) for e in self.registry.entries()}

"""Rankers and strategies. To plug in a new one, add it to RANKERS or STRATEGIES."""

import random
import re

from ..discovery import SemanticRanker
from ..trust import TrustAware
from .harness import stable_hash

_STOPWORDS = frozenset(
    "a an and are as at be but by can do for from how i if in into is it its me my of on or our so "
    "some that the them this to us was we what when which why with you your".split()
)


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _STOPWORDS


class LexicalRanker:
    """Placeholder baseline, not semantic: counts tokens shared by the query and name + description."""

    def __init__(self, agents):
        self.docs = {a.id: _tokens(f"{a.name} {a.description}") for a in agents}

    def rank(self, query):
        q = _tokens(query)
        return [(agent_id, float(len(q & doc))) for agent_id, doc in self.docs.items()]


class TopOne:
    """The semantic-only slot: always the best ranked candidate."""

    def __init__(self, seed):
        pass

    def choose(self, query, candidates):
        return candidates[0].agent.id

    def update(self, agent_id, success, latency_ms):
        pass


class RandomTopK(TopOne):
    def __init__(self, seed, k=3):
        self.k = k
        self.rng = random.Random(stable_hash("random-top-k", seed))

    def choose(self, query, candidates):
        return self.rng.choice(candidates[: self.k]).agent.id


RANKERS = {"lexical": LexicalRanker, "semantic": SemanticRanker}
ROUTING_RANKER = "semantic"  # whose candidates the strategies receive
STRATEGIES = {"top1": TopOne, "random-top3": RandomTopK, "trust-aware": TrustAware}

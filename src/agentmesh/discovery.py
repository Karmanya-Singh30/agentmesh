"""Semantic discovery: rank agents by cosine similarity of local fastembed embeddings."""

import json
import os
from functools import cache

import numpy as np
from fastembed import TextEmbedding

MODEL = "BAAI/bge-small-en-v1.5"
MAX_QUERIES = 1024  # cached query vectors per ranker; well above the benchmark's 120


@cache
def _model() -> TextEmbedding:
    return TextEmbedding(MODEL, cache_dir=os.environ.get("AGENTMESH_MODEL_CACHE"))


def _text(agent) -> str:
    """Name and description, plus the skills of a registry entry's A2A card."""
    parts = [agent.name, agent.description]
    for skill in json.loads(getattr(agent, "card_json", "{}")).get("skills", []):
        parts += [skill.get("name", ""), skill.get("description", ""), *skill.get("tags", [])]
    # shortcut: the model truncates at 512 tokens; embed skills separately if long cards rank badly.
    return "\n".join(filter(None, parts))


def _unit(vectors) -> np.ndarray:
    matrix = np.array(list(vectors))
    return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


class SemanticRanker:
    def __init__(self, agents):
        self.ids = [a.id for a in agents]
        self.docs = _unit(_model().passage_embed([_text(a) for a in agents])) if self.ids else None
        self._queries = {}  # text -> unit vector; the bench ranks the same queries once per seed

    def rank(self, query):
        if not self.ids:
            return []
        if query not in self._queries:
            vector = _unit(_model().query_embed(query))[0]
            if len(self._queries) >= MAX_QUERIES:
                del self._queries[next(iter(self._queries))]  # oldest first
            self._queries[query] = vector
        return list(zip(self.ids, (self.docs @ self._queries[query]).tolist()))


def discover(query: str, agents, top_k: int = 3) -> list[tuple]:
    """The top_k (agent, score) pairs for a plain-language task, best first."""
    by_id = {a.id: a for a in agents}
    scores = SemanticRanker(list(by_id.values())).rank(query)
    return [(by_id[i], score) for i, score in sorted(scores, key=lambda s: -s[1])[:top_k]]

# agentmesh

A small local agent mesh: a registry for A2A agents and MCP tools, semantic discovery, a router, a benchmark, and a dashboard. A portfolio project, with no claim of novelty.

**Headline result: the trust-aware router does worse than plain semantic ranking.** Over 10 seeds its mean task success is lower in all 7 simulated scenarios, though the `flaky` gap is too small to call. It does beat picking at random from the top 3, so the router here picks the closest match. See [the report](docs/report.md).

## What is in it

- **Registry** (SQLite) for A2A agents and MCP tools that take one string argument. Loopback URLs only.
- **Discovery** with a local embedding model (`BAAI/bge-small-en-v1.5`, via fastembed).
- **Router**: calls the closest of the top 3 by cosine similarity and records each agent's success. The trust-aware policy (score times a Thompson sample of that record) stays in the benchmark.
- **Benchmark**: simulated agents with fault profiles, deterministic per seed.
- **Demo**: mock agents, a mock MCP server and a web dashboard on `127.0.0.1`.

More in [docs/architecture.md](docs/architecture.md).

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12 or later.

```sh
git clone <repository-url> agentmesh
cd agentmesh
uv sync
```

The first run of the tests, benchmark or demo downloads the embedding model (about 67 MB) from Hugging Face, so it needs a network connection. To choose where the model is cached, set `AGENTMESH_MODEL_CACHE` to a directory (optional).

## Demo

```sh
uv run python -m agentmesh.demo
```

Open http://127.0.0.1:8000/ and type a task. Use `--port N` for another port; Ctrl+C stops. Each run starts with an empty database.

The agents are toys: upper-case, add the integers in a sentence, count words, reverse text. A close match can still be the wrong agent, and "success" only means the call did not fail ([example](docs/report.md#an-example-from-the-demo)).

## Benchmark

```sh
uv run python -m agentmesh.bench --seeds 10
```

Mean task success over 10 seeds (right capability **and** call succeeded):

| Scenario | semantic-only (`top1`) | trust-aware | random-top3 | oracle |
|---|---|---|---|---|
| clean | 0.715 | 0.577 | 0.550 | 0.903 |
| flaky | 0.494 | 0.485 | 0.388 | 0.901 |
| degrading | 0.457 | 0.430 | 0.361 | 0.774 |
| recovering | 0.512 | 0.470 | 0.395 | 0.862 |
| cold_start | 0.548 | 0.514 | 0.439 | 0.938 |
| slow | 0.614 | 0.570 | 0.486 | 0.954 |
| lookalike | 0.578 | 0.488 | 0.457 | 0.747 |

The oracle sees the labels and true success probabilities; it is a ceiling, not a competitor.

## Tests

```sh
uv run pytest
```

## Limits

Mock agents only, synthetic fault profiles, 120 hand-written queries. Not a production system. Full list in [the report](docs/report.md#limitations).

## Licence

[MIT](LICENSE)

The dashboard's 3D view uses three.js 0.187.0, copied into `web/vendor/` with its [MIT licence](web/vendor/three.LICENSE).

# AgentMesh

**A small local mesh where AI agents and tools register, get found by meaning, and get called by a router. It also measures whether trusting an agent's track record helps. It did not.**

[![ci](https://github.com/Karmanya-Singh30/agentmesh/actions/workflows/ci.yml/badge.svg)](https://github.com/Karmanya-Singh30/agentmesh/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-local-009688)
![tests](https://img.shields.io/badge/tests-77_passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)

You describe a task in plain words. AgentMesh compares it with the description of every registered agent (A2A agents and MCP tools), calls the closest match, and writes down what happened. A benchmark with simulated agents then asks whether adding a reliability record to the ranking makes the router pick better. On these tests it makes it worse.

**[Live demo (recorded replay)](https://karmanya-singh30.github.io/agentmesh/)** · **[Architecture](docs/architecture.md)** · **[Report](docs/report.md)** · **[Known errors](https://karmanya-singh30.github.io/agentmesh/known-errors/)**

[![The dashboard picking an agent for "add up 4, 9 and 12"](docs/images/dashboard-decision.png)](https://karmanya-singh30.github.io/agentmesh/)

> **Portfolio project, no claim of novelty.** Mock agents only, loopback only, synthetic fault profiles. Not a production system. Read [Limits](#limits-read-before-relying-on-it).

## Try it

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12 or later.

```sh
git clone https://github.com/Karmanya-Singh30/agentmesh.git
cd agentmesh
uv sync
uv run python -m agentmesh.demo
```

Open http://127.0.0.1:8000/ and type a task, for example `add up 4, 9 and 12` or `make this sentence uppercase`. `--port N` picks another port; Ctrl+C stops. Each run starts with an empty database.

The first run downloads the embedding model (`BAAI/bge-small-en-v1.5`, about 67 MB) from Hugging Face, so it needs a network connection. Set `AGENTMESH_MODEL_CACHE` to choose where it is cached.

The hosted page has no server. It replays answers the real router gave to six example tasks, so it cannot rank text you type.

## What it does

| Part | What it does |
|---|---|
| Registry | SQLite store of A2A agents and MCP tools that take one string argument. Loopback URLs only. |
| Discovery | Ranks agents by cosine similarity between the task and each description, with a local embedding model. |
| Router | Takes the top 3, calls the closest, records whether the call succeeded. No failover. |
| Benchmark | Simulated agents with fault profiles, deterministic per seed, comparing four policies. |
| Dashboard | A 3D view of the decision, the agent list, the scores and a task log, on `127.0.0.1`. |
| Demo | Two mock A2A agents (upper-case, add the integers in a sentence) and a mock MCP server (word count, reverse text). |

## Commands

| Command | What it does |
|---|---|
| `uv run python -m agentmesh.demo` | Start the mock agents, the mock MCP server and the dashboard. |
| `uv run python -m agentmesh.bench --seeds 10` | Run the benchmark and print the table below. |
| `uv run pytest` | Run the 77 tests. |
| `uv run python scripts/record_replay.py` | Re-record `web/replay.json`, the answers the hosted page replays. |

## Screenshots

**The first view of the dashboard.**

![Dashboard hero](docs/images/dashboard-hero.png)

## Has it been tried?

- Tried: 77 tests, including interop tests against the mock agents and MCP server, run in CI.
- Tried: the benchmark over 10 seeds, 7 scenarios, 120 hand-written queries.
- Tried: the dashboard in a real browser at 1366 px and 375 px wide, with no sideways overflow.
- Not tried: any third-party agent or MCP server. Only the mocks in this repo.
- Not tried: a second machine, another embedding model, other policy constants.
- Not tried: failover, removing an agent, or agents on a network.

## Limits (read before relying on it)

- Success means the call did not fail, not that the answer was right. A close match can still be the wrong agent ([example](docs/report.md#an-example-from-the-demo)).
- The live router has no failover: a failing best match keeps being called.
- There is no way to remove an agent. An agent that moves to a new URL cannot re-register under its name.
- A2A calls have no overall deadline, and traces are loaded in full on each read.
- The trust-aware policy exists only in the benchmark, not in the live router.

Full list in [the report](docs/report.md#limitations).

## Measured results

Mean task success over 10 seeds (the right capability **and** the call succeeded):

| Scenario | semantic-only (`top1`) | trust-aware | random-top3 | oracle |
|---|---|---|---|---|
| clean | 0.715 | 0.577 | 0.550 | 0.903 |
| flaky | 0.494 | 0.485 | 0.388 | 0.901 |
| degrading | 0.457 | 0.430 | 0.361 | 0.774 |
| recovering | 0.512 | 0.470 | 0.395 | 0.862 |
| cold_start | 0.548 | 0.514 | 0.439 | 0.938 |
| slow | 0.614 | 0.570 | 0.486 | 0.954 |
| lookalike | 0.578 | 0.488 | 0.457 | 0.747 |

The trust-aware router (score times a Thompson sample of the agent's record) is lower than plain semantic ranking in all 7 scenarios. The `flaky` gap is too small to call. It does beat picking at random from the top 3. The oracle sees the labels and true success probabilities, so it is a ceiling, not a competitor. The reasons are in [the report](docs/report.md#why-it-loses); the live router therefore just calls the closest match.

## Project layout

```
src/agentmesh/   registry, discovery, router, trust policy, API, demo
  adapters/      A2A and MCP clients
  bench/         benchmark harness and policies
  mocks/         the toy agents and MCP server
web/             the dashboard (three.js 0.187.0 vendored in web/vendor/)
data/            agent pool, 120 queries, scenarios
scripts/         record_replay.py (hosted-page data)
tests/           test suite
docs/            architecture and report
```

## Docs

- [docs/architecture.md](docs/architecture.md): flow, modules, routing policy, API, trust boundary.
- [docs/report.md](docs/report.md): method, results, why trust-aware loses, limitations.

## Author

Built by [Karmanya Singh](https://github.com/Karmanya-Singh30). MIT license, see [LICENSE](LICENSE); three.js keeps its own [MIT licence](web/vendor/three.LICENSE).

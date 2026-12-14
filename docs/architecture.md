# Architecture

## Flow

```
task -> SemanticRanker -> top 3 -> closest match -> Registry.call -> A2A or MCP adapter
                                                          |
                        TrustAware record <- success/failure, saved as a trace
```

## Modules (`src/agentmesh/`)

| Module | Role |
|---|---|
| `registry.py` | SQLite store of agents and traces; dispatches calls by protocol |
| `adapters/a2a.py` | Fetches A2A agent cards and calls agents |
| `adapters/mcp.py` | Lists MCP tools and calls them over streamable HTTP |
| `discovery.py` | Cosine similarity of local embeddings (name, description, A2A skills) |
| `trust.py` | Each agent's record, and the trust-aware policy the benchmark tests |
| `router.py` | Ties discovery, policy, call and trace together |
| `api.py`, `demo.py` | FastAPI app and the one-command demo; the page is in `web/` |
| `bench/` | Harness, rankers and strategies |
| `mocks/` | Two A2A agents and one MCP server |

## Routing policy

- Candidates: the 3 agents with the highest cosine score. The router calls the first. The record below does not change the choice, so a failing best match keeps being called.
- Each agent has a Beta record, starting at Beta(1,1).
- Benchmark only (`trust-aware`): utility = cosine score (floored at 0) x a random sample from the agent's Beta record. The highest wins.
- Each outcome first discounts all agents' evidence by 0.99, then adds the success or failure.
- Latency is not part of the policy.
- Feedback is whether the call succeeded, not whether the answer was right.
- Reliability is rebuilt from the saved traces on restart.

## API

| Route | Result |
|---|---|
| `GET /` | Dashboard |
| `GET /api/agents` | Agents with reliability |
| `GET /api/traces` | Latest 50 traces, oldest first |
| `POST /api/tasks` with `{"task": "..."}` | Routes the task and returns the trace |

`POST` errors: 409 no agents, 413 body over 16 KB, 415 not JSON, 422 empty or over 1000 characters.

## Trust boundary

Agents are treated as untrusted.

- Only `localhost`, `127.0.0.1` and `::1` agent URLs are accepted.
- A name already registered from one URL cannot be taken over from another.
- The demo API binds to `127.0.0.1`, checks the Host header, sends no CORS headers, sets a Content-Security-Policy and requires a JSON content type.
- The dashboard writes agent text with `textContent` only.

There is no authentication. This is built for one user on one machine.

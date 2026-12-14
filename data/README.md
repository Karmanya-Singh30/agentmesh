# Benchmark data (frozen)

**Frozen.** Later tasks must not edit these files or tune rankers, strategies or parameters on individual queries, their labels or these scenarios' parameters. Any change makes earlier results incomparable.

- `pool.json`: 30 simulated agents, 10 capabilities, 3 agents each with similar descriptions. Confusable pairs: translation / language-detection, summarization / keyword-extraction, grammar-correction / tone-rewriting, code-review / bug-fixing, meeting-scheduling / reminders.
- `queries.jsonl`: 120 user-style queries, 12 per capability, hand-written for this benchmark (synthetic, not collected from users).
- `scenarios.json`: steps per seed (1200, about 40 calls per agent if traffic were even), fault profiles, scenarios.

Run: `uv run python -m agentmesh.bench --seeds 10`

## Model

- Success and latency depend only on (seed, scenario, agent, step), where step is the global position in the run. An agent's outcome at a step is the same under every strategy, and profiles change with time whether or not anyone calls the agent.
- Latency is the profile's base times a uniform factor in [0.8, 1.2]; failed calls take as long as successful ones.
- A scenario is either three profiles (slot 0, 1, 2), with the sibling that gets each slot shuffled per seed and capability so descriptions cannot predict reliability, or a capability-to-profile map that gives all siblings the same profile (`lookalike`, fixed across seeds).
- Task success = right capability and the call succeeded. Strategies are told only whether the call succeeded, not whether the capability was right.

| Profile | p(success) | latency ms |
|---|---|---|
| stable | 0.9 | 200 |
| mediocre | 0.6 | 200 |
| flaky | 0.5 | 250 |
| degrading (good then bad) | 0.95 until step 600, then 0.2 | 200 |
| recovering (bad then good) | 0.1 until step 300, then 0.95 | 200 |
| cold_start | 0.5 at 2000 ms until step 60, then 0.95 at 200 ms | |
| slow | 0.95 | 1500 |

| Scenario | Slots | Purpose |
|---|---|---|
| clean | stable x3 | All equal: trust cannot help |
| flaky | stable, flaky x2 | History should help |
| degrading | degrading, mediocre x2 | History should help, after some lag |
| recovering | recovering, mediocre x2 | Tests whether a router notices a recovery (see below) |
| cold_start | cold_start, mediocre x2 | The best agent is weak and slow only at the start |
| slow | slow, stable, flaky | Success against latency trade-off |
| lookalike | per capability | In each confusable pair the first capability is stable, the second mediocre. A router that trades relevance for reliability may drift to the wrong neighbour |

## Whether trust-aware routing loses anywhere

Measured result: trust-aware loses to `top1` in these scenarios; see [the report](../docs/report.md). Profiles change with time, so a router's choices never change outcomes, and no scenario here is known to make a history router lose for a reason specific to that scenario. None was tuned against a particular router.

Readings before T5, with a reference router (greedy on a decayed success score, alpha 0.2, top 3; no relevance weighting), 10 seeds, task success:

| Scenario, discovery | top-1 | reference | oracle |
|---|---|---|---|
| recovering, perfect (cheats with the label) | 0.643 | 0.750 | |
| lookalike, perfect | 0.752 | 0.752 | 0.752 |
| lookalike, lexical | 0.228 | 0.163 | 0.753 |
| clean, lexical | 0.271 | 0.183 | 0.904 |

- `recovering`: the reference router notices the recovery and wins.
- `lookalike` cannot show a loss with perfect discovery, because siblings are identical. The lexical loss is no evidence for the trap: the router loses about as much in `clean`, by drifting from the better-ranked candidate.

## `oracle`

It knows the label and each agent's success probability at the current step, and picks the best right-capability agent. Choices do not change the world, so this is an upper bound on **task success** in expectation. A single seed can beat it by luck. It is not a bound on latency (about 1500 ms in `slow`).

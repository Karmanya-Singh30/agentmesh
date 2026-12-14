# Report: does trust-aware routing help?

In this benchmark, **no**. The trust-aware router has lower mean task success than semantic-only routing in all 7 scenarios. At 10 seeds `flaky` is a tie and the other 6 are losses. It is above random choice from the top 3 in all 7.

## Method

- **Pool:** 30 simulated agents, 10 capabilities, 3 agents per capability with similar descriptions.
- **Queries:** 120, 12 per capability, hand-written for this benchmark. Data and scenarios are in [`data/`](../data/README.md).
- **Run:** 1200 steps per seed. An agent's success and latency at a step depend only on (seed, scenario, agent, step), so strategies face the same outcomes.
- **Task success:** the chosen agent has the right capability **and** the call succeeded. The strategy is told only the second part.
- **Strategies:** all receive the same semantic ranking.
  - `top1`: always the best-ranked agent (semantic-only).
  - `random-top3`: uniform choice among the top 3.
  - `trust-aware`: see [architecture](architecture.md#routing-policy).
  - `oracle`: knows the labels and true success probabilities. A ceiling on task success in expectation, not on latency.
- **Fixed policy:** top 3, discount 0.99 and prior Beta(1,1) were set before the first trust-aware run and not tuned afterwards, according to the project log. The log is not published, so this repo cannot prove it.

Scenarios (profiles are listed in [`data/README.md`](../data/README.md)):

| Scenario | The 3 agents of each capability |
|---|---|
| clean | all stable |
| flaky | one stable, two flaky |
| degrading | one good then bad, two mediocre |
| recovering | one bad then good, two mediocre |
| cold_start | one weak and slow at first, two mediocre |
| slow | one reliable but slow, one stable, one flaky |
| lookalike | in each pair of confusable capabilities, one is stable and one mediocre |

## Results

Discovery, 10 seeds:

| Ranker | Top-1 | MRR |
|---|---|---|
| lexical (word overlap) | 0.302 +/- 0.019 | 0.450 +/- 0.019 |
| semantic | 0.792 +/- 0.000 | 0.861 +/- 0.000 |

Routing, from `uv run python -m agentmesh.bench --seeds 10`. Mean +/- sample standard deviation over seeds:

| Scenario | Strategy | Task success | Simulated latency ms |
|---|---|---|---|
| clean | top1 | 0.715 +/- 0.010 | 199.6 +/- 0.9 |
| clean | random-top3 | 0.550 +/- 0.013 | 200.4 +/- 0.7 |
| clean | trust-aware | 0.577 +/- 0.016 | 199.8 +/- 0.6 |
| clean | oracle | 0.903 +/- 0.011 | 199.8 +/- 0.9 |
| flaky | top1 | 0.494 +/- 0.035 | 235.0 +/- 5.5 |
| flaky | random-top3 | 0.388 +/- 0.022 | 233.1 +/- 3.7 |
| flaky | trust-aware | 0.485 +/- 0.029 | 219.7 +/- 4.7 |
| flaky | oracle | 0.901 +/- 0.010 | 200.0 +/- 0.6 |
| degrading | top1 | 0.457 +/- 0.006 | 199.7 +/- 0.5 |
| degrading | random-top3 | 0.361 +/- 0.017 | 200.0 +/- 0.6 |
| degrading | trust-aware | 0.430 +/- 0.015 | 200.2 +/- 0.8 |
| degrading | oracle | 0.774 +/- 0.009 | 200.0 +/- 0.6 |
| recovering | top1 | 0.512 +/- 0.013 | 200.0 +/- 0.7 |
| recovering | random-top3 | 0.395 +/- 0.010 | 200.2 +/- 0.4 |
| recovering | trust-aware | 0.470 +/- 0.012 | 200.0 +/- 0.6 |
| recovering | oracle | 0.862 +/- 0.011 | 200.2 +/- 0.8 |
| cold_start | top1 | 0.548 +/- 0.022 | 224.5 +/- 6.4 |
| cold_start | random-top3 | 0.439 +/- 0.013 | 225.2 +/- 4.1 |
| cold_start | trust-aware | 0.514 +/- 0.034 | 224.5 +/- 5.7 |
| cold_start | oracle | 0.938 +/- 0.005 | 199.9 +/- 0.7 |
| slow | top1 | 0.614 +/- 0.042 | 577.4 +/- 103.3 |
| slow | random-top3 | 0.486 +/- 0.016 | 626.5 +/- 54.9 |
| slow | trust-aware | 0.570 +/- 0.016 | 793.2 +/- 116.0 |
| slow | oracle | 0.954 +/- 0.005 | 1502.1 +/- 6.5 |
| lookalike | top1 | 0.578 +/- 0.007 | 199.7 +/- 0.6 |
| lookalike | random-top3 | 0.457 +/- 0.008 | 200.3 +/- 0.9 |
| lookalike | trust-aware | 0.488 +/- 0.014 | 199.9 +/- 0.5 |
| lookalike | oracle | 0.747 +/- 0.009 | 199.8 +/- 0.9 |

Latency is modelled, not measured.

### Checks outside the CLI

Reproduce them with `uv run python -m agentmesh.bench --paired --seeds 10` (or `30`). The 10-seed column below is the difference of the rounded figures in the table above, so it can differ from the script's output by 0.001.

Trust-aware minus `top1`, task success, compared seed by seed:

| Scenario | 10 seeds: mean difference | 30 seeds: mean difference +/- standard error |
|---|---|---|
| clean | -0.138 | -0.135 +/- 0.002 |
| flaky | -0.009 (lower in 5 of 10 seeds: a tie) | -0.018 +/- 0.006 (lower in 17 of 30) |
| degrading | -0.027 | -0.040 +/- 0.003 |
| recovering | -0.042 | -0.038 +/- 0.003 |
| cold_start | -0.034 | -0.037 +/- 0.005 |
| slow | -0.044 | -0.044 +/- 0.008 |
| lookalike | -0.090 | -0.094 +/- 0.003 |

## Why it loses

The measurement (10 and 30 seeds, the `--paired` command above): the trust-aware router picks an agent with the right capability about 0.63 to 0.65 of the time, against 0.79 for `top1`. Its calls succeed as often or more often (equal in `clean`), which does not make up the difference. The same command prints call success and the `random-top3` right-capability share.

Because of this result the live router calls the `top1` choice. `trust-aware` is still benchmarked, unchanged.

The explanation below is **inference**. No ablation was run.

- The feedback is call success only. A wrong-capability agent that replies counts as a success, so the router cannot learn capability from it.
- The 0.99 discount limits the total evidence to about 100 outcomes, roughly 3 per agent across 30 agents. The samples probably stay wide and often outweigh small differences in cosine score.
- In `clean` there is no reliability difference to learn, yet the router still leaves the best-ranked agent often. It picks the right capability only slightly more often than `random-top3`.

The policy does learn something: it is above `random-top3` everywhere, and in `flaky` its latency moves towards the stable sibling. It ignores latency, so in `slow` nothing steers it away from the 1500 ms agent.

## An example from the demo

Task: "add up 3 and 4 and 5". Discovery ranked `sum-agent` first (score 0.647). The trust-aware router, live at the time, chose `mock-mcp.word_count` (0.604), which replied `7`, the number of words. The call did not fail, so it counted as a success and that agent's reliability rose from 50% to 67%.

The mock `sum-agent` then accepted only bare integers, so it would have failed on this wording too. It now reads sentences, and the live router calls the closest match. The point about `trust-aware` stands: it rewards a reply, not a correct answer.

## Limitations

**Evidence**
- Mock agents only. No real third-party agents or MCP servers were tried.
- Fault profiles are synthetic.
- The query set is small (120), hand-written and frozen; it is not collected from users.
- One embedding model and one text format were tried.
- One policy with one set of constants. No ablation, no other k, discount or prior, and no feedback that includes correctness.
- Results were not checked on a second machine.

**Code**
- Success means the call succeeded, not that the answer was right.
- The live router has no failover: a failing best match keeps being called.
- There is no way to remove an agent. An agent that moves to a new URL cannot re-register under its name, and MCP tools a server drops stay registered.
- A2A calls have no overall deadline. Reply size is not capped for A2A; for MCP the text is cut only after the body is read.
- Traces are loaded in full at startup and on each read.
- The model reads at most 512 tokens, so long agent cards are truncated.
- Concurrent routing was not tested. The server stalls while the model loads.
- The demo and benchmark need a source checkout; `web/` and `data/` are not packaged.

"""python -m agentmesh.bench --seeds 10"""

import argparse
import time

from .harness import load, run
from .plugins import RANKERS, ROUTING_RANKER, STRATEGIES


def main(argv=None):
    parser = argparse.ArgumentParser(prog="agentmesh.bench")
    parser.add_argument("--seeds", type=int, default=10)
    args = parser.parse_args(argv)
    if args.seeds < 1:
        parser.error("--seeds must be at least 1")

    start = time.perf_counter()
    data = load()
    found, routing = run(data, RANKERS, ROUTING_RANKER, STRATEGIES, args.seeds)
    capabilities = len(set(data.capability.values()))
    print(f"seeds={args.seeds} steps_per_seed={data.steps} agents={len(data.agents)} "
          f"capabilities={capabilities} queries={len(data.queries)}")
    print("values are mean +/- sample std over seeds\n")
    print(f"{'ranker':<12} {'top-1':<17} {'MRR':<17}")
    for name, ((top1, top1_sd), (mrr, mrr_sd)) in found.items():
        print(f"{name:<12} {top1:.3f} +/- {top1_sd:.3f}   {mrr:.3f} +/- {mrr_sd:.3f}")
    print(f"\nrouting candidates from ranker: {ROUTING_RANKER}")
    print(f"{'scenario':<12} {'strategy':<12} {'task success':<17} {'sim latency ms':<17}")
    for scenario, rows in routing.items():
        for name, ((ok, ok_sd), (lat, lat_sd)) in rows.items():
            print(f"{scenario:<12} {name:<12} {ok:.3f} +/- {ok_sd:.3f}   {lat:6.1f} +/- {lat_sd:.1f}")
    print(f"\nwall-clock (not deterministic): {time.perf_counter() - start:.1f} s")


if __name__ == "__main__":
    main()

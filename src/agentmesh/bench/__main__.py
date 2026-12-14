"""python -m agentmesh.bench --seeds 10"""

import argparse
import time

from .harness import load, paired, run
from .plugins import RANKERS, ROUTING_RANKER, STRATEGIES


def main(argv=None):
    parser = argparse.ArgumentParser(prog="agentmesh.bench")
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--paired", action="store_true",
                        help="only the report's seed-by-seed trust-aware minus top1 comparison")
    args = parser.parse_args(argv)
    if args.seeds < 1:
        parser.error("--seeds must be at least 1")

    start = time.perf_counter()
    data = load()
    if args.paired:
        rows = paired(data, RANKERS[ROUTING_RANKER](data.agents), STRATEGIES, args.seeds)
        print(f"seeds={args.seeds}  trust-aware minus top1, task success, seed by seed")
        print(f"{'scenario':<12} {'mean diff':>9} {'std err':>8} {'seeds lower':>12}   "
              "right capability: trust-aware / top1 / random-top3   call success: trust-aware / top1")
        for scenario, (diff, error, lower, right, called) in rows.items():
            print(f"{scenario:<12} {diff:>+9.3f} {error:>8.3f} {lower:>9}/{args.seeds:<2}   "
                  f"{right['trust-aware']:.3f} / {right['top1']:.3f} / {right['random-top3']:.3f}   "
                  f"{called['trust-aware']:.3f} / {called['top1']:.3f}")
        return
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

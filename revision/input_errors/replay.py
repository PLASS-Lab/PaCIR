"""Re-run the public solver on recorded, window-local interventions at K=1."""

import argparse
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from verify import HERE, STATES, read_gzip, require

# One example per redistributable domain, with all three perturbations and
# differing first-exposure outcomes. These examples do not estimate error rates.
EXAMPLES = ("w2169", "w1534", "w2242", "w0432")


def solve(window, record, arm, positions, classes):
    Fragment, Problem, evaluate = classes
    width = len(str(window["candidate_count"]))
    names = [str(i).zfill(width) for i in range(window["candidate_count"])]
    universe = frozenset(names)
    supports = [frozenset(names[i] for i in row) for row in window["supports"]]
    error = arm.removesuffix("_withheld")
    target = record["edits"].get(error)
    if error == "omission":
        t, candidate = target
        supports[t-1] = supports[t-1] - {names[candidate]}
    edges = []
    ordinal = Counter()
    for packet in window["packets"]:
        created = packet["created"]
        packet_id = f"r{created}:{ordinal[created]}"
        ordinal[created] += 1
        if created % 2:
            continue
        endpoints = [packet["left"], packet["right"]]
        kind = packet["kind"]
        if error in ("false_same", "false_different") and endpoints == target:
            if arm.endswith("_withheld"):
                continue
            kind = "same" if error == "false_same" else "different"
        edges.append((packet_id, created, kind, tuple(endpoints)))
    edges.sort()
    evaluated = 0
    reached_limit = False
    for t in positions:
        expected = STATES[record["verdicts"][arm][t-1]]
        if reached_limit:
            require(expected == "NOT_EVALUATED", f"unexpected archived continuation at t={t}")
            continue
        slots = tuple(f"e{i}" for i in range(min(t, len(universe))))
        fragments = tuple(Fragment(s, frozenset(slots)) for s in supports[:t])
        same = tuple(pair for _, created, kind, pair in edges if created <= t and kind == "same")
        different = tuple(pair for _, created, kind, pair in edges if created <= t and kind == "different")
        problem = Problem(universe, slots, {s: universe for s in slots}, fragments, 1, same, different)
        result = evaluate(problem, t, scope="occupied_targets")
        require(result.verdict == expected, f"{arm} at t={t}: {result.verdict} != {expected}")
        reached_limit = result.verdict == "UNKNOWN"
        evaluated += 1
    return evaluated


def init_worker(code_dir):
    sys.path.insert(0, code_dir)


def replay_one(task):
    from engine_exact_hall import evaluate_prefix
    from monitor import Fragment, Problem
    key, window, record, first = task
    events = 0
    for arm in record["verdicts"]:
        if not first:
            positions = range(1, len(window["supports"]) + 1)
        elif arm == "clean":
            positions = sorted({values[0] for values in record["edits"].values()})
        else:
            positions = [record["edits"][arm.removesuffix("_withheld")][0]]
        try:
            events += solve(window, record, arm, positions, (Fragment, Problem, evaluate_prefix))
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc
    return len(record["verdicts"]), events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=HERE.parents[1])
    parser.add_argument("--workers", type=int, default=1, help="number of independent window workers")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--window", nargs="+", help="public wNNNN identifiers")
    group.add_argument("--all-public", action="store_true", help="all four redistributable domains; can take hours")
    parser.add_argument("--first-exposure", action="store_true",
                        help="only prefixes used for the primary paired comparison")
    args = parser.parse_args()
    inputs = read_gzip(args.repo / "data" / "inputs.json.gz")
    runs = read_gzip(HERE / "public_runs.json.gz")
    keys = sorted(inputs) if args.all_public else (args.window or EXAMPLES)
    require(args.workers > 0, "workers must be positive")
    require(all(key in inputs and key in runs for key in keys), "expected public window IDs")
    tasks = [(key, inputs[key], runs[key], args.first_exposure) for key in keys]
    code_dir = str((args.repo / "code").resolve())
    jobs = events = 0
    if args.workers == 1:
        init_worker(code_dir)
        for arms, prefixes in map(replay_one, tasks):
            jobs += arms
            events += prefixes
    else:
        with ProcessPoolExecutor(args.workers, initializer=init_worker, initargs=(code_dir,)) as pool:
            for arms, prefixes in pool.map(replay_one, tasks, chunksize=1):
                jobs += arms
                events += prefixes
    print(f"Fresh SAT replay agrees with archived verdicts: {len(keys)} windows, {jobs} arms, {events} evaluated prefixes.")


if __name__ == "__main__":
    main()

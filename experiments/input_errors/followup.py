"""Audit §S8 from first exposure to first inconsistency using fresh public SAT decisions."""

import argparse
import gzip
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter


def init(repo):
    sys.path.insert(0, str(repo / "experiments" / "input_errors"))
    sys.path.insert(1, str(repo / "code"))


def one(task):
    from monitor import Fragment, Problem
    from engine_exact_hall import evaluate_prefix
    from replay import solve
    from verify import definitive_error, followup, require

    key, window, record = task
    exposed = record["edits"]["false_same"][0]
    labels = window["reference_risk"]["1"]
    category = None
    seen_error = False

    def evaluate(problem, t, *, scope):
        nonlocal seen_error, category
        result = evaluate_prefix(problem, t, scope=scope)
        if result.verdict == "INCONSISTENT":
            if t == exposed:
                category = "inconsistent_at_exposure"
            elif seen_error:
                category = "error_then_inconsistent"
            else:
                category = "inconsistent_later"
        elif result.verdict == "UNKNOWN":
            category = "censored_without_observed_inconsistency"
        else:
            seen_error |= definitive_error(result.verdict, labels[t])
        return result

    def positions():
        for t in range(exposed, len(window["supports"]) + 1):
            if category is not None:
                return
            yield t

    # solve compares each freshly evaluated verdict with the corresponding
    # archive value. Traversal and classification use only fresh verdicts.
    n = solve(window, record, "false_same", positions(), (Fragment, Problem, evaluate))
    observed = category or "complete_no_inconsistency"
    expected = followup(record["verdicts"]["false_same"], labels, exposed)
    require(observed == expected, f"{key}: {observed} != {expected}")
    return observed, n


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path,
                        default=Path(__file__).resolve().parents[2])
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    repo = args.repo.resolve()
    if args.workers <= 0:
        parser.error("workers must be positive")
    started = perf_counter()
    folder = repo / "experiments" / "input_errors"
    with gzip.open(repo / "data" / "inputs.json.gz", "rt", encoding="utf-8") as f:
        inputs = json.load(f)
    with gzip.open(folder / "public_runs.json.gz", "rt", encoding="utf-8") as f:
        records = json.load(f)
    tasks = [(k, inputs[k], v) for k, v in records.items() if "false_same" in v["edits"]]
    if len(tasks) != 1743:
        raise ValueError("public false-same window count")
    public = Counter()
    events = 0
    with ProcessPoolExecutor(args.workers, initializer=init, initargs=(repo,)) as pool:
        for category, n in pool.map(one, tasks, chunksize=1):
            events += n
            public[category] += 1
    with (folder / "callhome_aggregates.json").open(encoding="utf-8") as f:
        callhome = Counter({r["category"]: r["count"] for r in json.load(f)["followup"] if r["error"] == "false_same"})
    for name, counts in (("Public fresh SAT", public), ("CallHome archived aggregates", callhome),
                         ("Combined", public + callhome)):
        numerator = counts["error_then_inconsistent"]
        later = numerator + counts["inconsistent_later"]
        print(f"{name}: windows={sum(counts.values())}, immediate={counts['inconsistent_at_exposure']}, "
              f"earlier incorrect definitive verdict / later inconsistency = {numerator}/{later}, "
              f"completed without inconsistency={counts['complete_no_inconsistency']}, "
              f"censored without observed inconsistency={counts['censored_without_observed_inconsistency']}.")
    total = public + callhome
    if sum(total.values()) != 1769 or total["error_then_inconsistent"] != 210 or total["inconsistent_later"] != 382:
        raise ValueError(f"Published §S8 ratio mismatch: {total}")
    print(f"PASS: {events} public prefixes checked against archived decisions, "
          f"{args.workers} workers, {perf_counter()-started:.2f} seconds.")


if __name__ == "__main__":
    main()

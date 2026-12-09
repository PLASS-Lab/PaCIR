"""Verify Supplement S6.4 and Table 2 against generated inputs and archived public records."""
import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from statistics import median
import sys

import synthetic


HERE = Path(__file__).resolve().parent
# Post-hoc witness positions (one-based). The third block below is the block
# forced to a single identifier. The first block is the remaining prefix.
WITNESSES = {
    "w0395": ((5, 9), (1, 2, 6, 8)),
    "w0525": ((8, 17, 18), (7, 9)),
    "w0642": ((3, 4), (5, 7)),
    "w2032": ((4, 5), (6,)),
    "w2049": ((4,), (2, 5)),
}


def build_problem(n_ids, supports, k, same=(), different=()):
    from monitor import Fragment, Problem
    ids = tuple(f"a{i:06d}" for i in range(n_ids))
    slots = tuple(f"e{i}" for i in range(min(n_ids, len(supports))))
    universe = frozenset(ids)
    fragments = tuple(Fragment((ids[i] for i in candidates), slots) for candidates in supports)
    return Problem(universe, slots, dict.fromkeys(slots, universe), fragments, k, same, different)


def verify_certificate(case, window, t):
    sets = list(map(set, case["supports"][:t]))
    second, last = WITNESSES[window]
    first = set(range(1, t+1)).difference(second, last)
    domains = [set.intersection(*(sets[i-1] for i in positions)) for positions in (first, second, last)]
    merged = set.intersection(*sets)
    assert len(merged) == 2 and domains[0] == domains[1] == merged
    assert merged < domains[2] and len(domains[2]) == 3
    assignments = [values for values in product(*domains) if len(set(values)) == len(values)]
    assert len(assignments) == 2 and [len(set(col)) for col in zip(*assignments)] == [2, 2, 1]
    owners = case["reference_partition"][:t]
    assert len(set(owners)) <= 2 and not case["reference_risk"]["1"][t-1]


def select_events(repo):
    events = {}
    targets = set()
    completed = 0
    with gzip.open(repo/"data"/"methods-k1.jsonl.gz", "rt", encoding="utf-8") as records:
        for line in records:
            task = json.loads(line)
            if task["method"] != "exact" or task["condition"] != "none":
                continue
            for event in task["records"]:
                verdict = event["verdict"]
                completed += verdict in ("SAFE", "DEFER", "ALERT")
                key = task["id"], event["event_time"]
                inspections = event["solver_metrics"].get("query_refinements", {})
                if verdict in ("ALERT", "DEFER") and not inspections.get("local_risk"):
                    assert verdict == "DEFER" and inspections["potential_refined_risk"] > 0
                    targets.add(key)
                if task["id"] in WITNESSES:
                    events[key] = event
    assert {w for w, _ in targets} == WITNESSES.keys()
    assert (completed, len(targets), len(events)) == (45553, 37, 135)
    return events, targets


def read_rounds(events, targets):
    """Reproduce published median round totals from individual recorded arm measurements."""
    with (HERE/"shortcut_measurements.csv").open(encoding="utf-8", newline="") as src:
        records = list(csv.DictReader(src))
    paired = defaultdict(list)
    for row in records:
        key = row["window"], int(row["event"])
        arm = row["version"]
        is_target = key in targets
        assert key in events and arm in ("A", "B")
        assert row["verdict"] == events[key]["verdict"]
        assert int(row["skipped"]) == int(is_target and arm == "B")
        paired[key, int(row["round"])].append(row)
    assert len(records) == 836 and len(paired) == 418
    for key in events:
        repeats = 6 if key in targets else 2
        orders = Counter()
        for ix in range(1, repeats+1):
            arms = paired[key, ix]
            orders["".join(row["version"] for row in arms)] += 1
            counts = {row["version"]:int(row["nonrisk"]) for row in arms}
            assert counts["B"] == (0 if key in targets else counts["A"])
        assert orders == {"AB":repeats//2, "BA":repeats//2}

    summary = {}
    for label, keys, n, expected in (("qualifying", targets, 6, (3.778,2.415)),
                                    ("all", set(events), 2, (12.696,11.366)),
                                    ("other", set(events)-targets, 2, (8.911,8.940))):
        totals = {arm:[] for arm in ("A", "B")}
        for ix in range(1, n+1):
            elapsed = Counter()
            inspections = Counter()
            for key in keys:
                for row in paired[key, ix]:
                    elapsed[row["version"]] += int(row["wall_ns"])
                    inspections[row["version"]] += int(row["nonrisk"])
            if label == "qualifying":
                assert (inspections["A"], inspections["B"]) == (343, 0)
            for arm in totals:
                totals[arm].append(elapsed[arm]/1e9)
        a, b = (median(totals[arm]) for arm in ("A","B"))
        assert (round(a, 3), round(b, 3)) == expected
        summary[label] = {"events":len(keys), "rounds":n, "median_seconds_A_B":[round(a,3),round(b,3)]}
        if label == "qualifying":
            summary[label]["percent_reduction"] = round(100*(1-b/a), 1)
            assert summary[label]["percent_reduction"] == 36.1
    return summary


def verify_corpus(repo, original, shortcut):
    events, targets = select_events(repo)
    with gzip.open(repo/"data"/"inputs.json.gz", "rt", encoding="utf-8") as src:
        inputs = json.load(src)
    histogram = Counter()
    baseline_inspections = shortcut_inspections = 0
    for (window, t), recorded in sorted(events.items()):
        case = inputs[window]
        assert case["domain"] in ("attack", "irc")
        problem = build_problem(case["candidate_count"], case["supports"][:t], 1)
        a, b = original(problem, t), shortcut(problem, t)
        for result in (a,b):
            assert (result.verdict,result.possible,result.certain,result.reason) == tuple(
                recorded[field] for field in ("verdict","possible","certain","reason"))
        qualifying = (window, t) in targets
        assert b.metrics["skipped_nonrisk"] == qualifying
        if qualifying:
            verify_certificate(case, window, t)
            baseline_inspections += a.metrics["query_refinements"]["nonrisk"]
            shortcut_inspections += b.metrics["query_refinements"].get("nonrisk",0)
            histogram[case["domain"],window] += 1
    by_domain = {domain:sorted(value for (dom,_),value in histogram.items() if dom == domain)
                 for domain in ("attack","irc")}
    assert by_domain == {"attack":[1,2,8], "irc":[4,22]}
    assert (baseline_inspections, shortcut_inspections) == (343, 0)
    return {"paired_live_verdicts":len(events), "selected_among_completed":[len(targets),45553],
            "counts_by_window":by_domain, "live_inspections_A_B":[baseline_inspections,shortcut_inspections],
            "recorded_original_timings":read_rounds(events, targets)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=HERE.parents[1],
                        help="root containing the original public code/ and data/ directories")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O: this verifier uses Python assertions.")
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo/"code"))
    from engine_exact_hall import evaluate_prefix as original
    from engine_shortcut import evaluate_prefix as shortcut

    def compare(case):
        problem = build_problem(len(case.universe), case.sets, case.k, case.same, case.different)
        return [engine(problem, len(case.sets)).verdict for engine in (original, shortcut)]

    print(json.dumps(synthetic.verify(compare), indent=2), flush=True)
    print(json.dumps(verify_corpus(repo, original, shortcut), indent=2), flush=True)


if __name__ == "__main__":
    main()

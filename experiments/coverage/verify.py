"""Matched interventions in S10.1–2 and source exclusion in S10.3."""
import argparse
import csv
import gzip
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
METHODS = ("pacir", "fs", "bayes")
LEVELS = (("1", 8), ("3", 24), ("5", 40), ("10", 80), ("20", 161), ("38.66", 313))
NAME = dict(S="SAFE", A="ALERT", D="DEFER", I="INCONSISTENT", U="UNKNOWN", N="NOT_EVALUATED")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def count_joint(windows, ch):
    single = read(HERE.parent / "input_errors" / "public_runs.json.gz")
    combined = read(HERE / "joint.json.gz")
    require(windows.keys() == single.keys() == combined.keys(), "Cohort")
    counts = {key: Counter(record) for key, record in ch["joint"].items()}
    follow = {key: Counter(record) for key, record in ch["follow"].items()}
    for uid, record in single.items():
        y = windows[uid]["reference_risk"]["1"]
        edits, prior = record["edits"], record["verdicts"]
        require(set(combined[uid]) == set(edits) - {"omission"}, "Available directions")
        for arm, seq in combined[uid].items():
            require(len(seq) == len(y)-1, "Joint trace length")
            t = max(edits["omission"][0], edits[arm][0])
            wrong = {}
            for tag, trace in [("clean", prior["clean"]), ("omit", prior["omission"]),
                               ("relation", prior[arm]), ("joint", seq)]:
                c = counts[arm + "/" + tag]
                code = trace[t-1]
                c[NAME[code]] += 1
                c["R" if y[t] else "N"] += 1
                c["FS"] += y[t] and code == "S"
                c["FA"] += not y[t] and code == "A"
                wrong[tag] = code == ("S" if y[t] else "A")
            f = follow[arm]
            f["new"] += wrong["joint"] and not (wrong["omit"] or wrong["relation"])
            bad = next((i for i in range(t, len(y)) if seq[i-1] == ("S" if y[i] else "A")), None)
            stop = seq.find("I", t-1)
            f["any_wrong"] += bad is not None
            f["before"] += bad is not None and stop >= 0 and bad <= stop
    fields = ("SAFE", "ALERT", "DEFER", "INCONSISTENT", "UNKNOWN", "FS", "R", "FA", "N")
    result = {key: [c[k] for k in fields] for key, c in counts.items()}
    for arm, c in follow.items():
        result[arm] = [c["new"], c["any_wrong"], c["before"]]
    return result


def sample(cues, dependent):
    yield "base/0", set()
    for rep in range(1, 51):
        def order(pair):
            return hashlib.sha256(f"matched-v1|{rep}|{pair[0]}|{pair[1]}".encode()).digest()
        ranked = sorted(cues, key=order)
        for mode in ("self", "random"):
            pool = ranked if mode == "random" else [z for z in ranked if z in dependent]
            for level, n in LEVELS:
                if mode == "self" and n == len(dependent) and rep > 1:
                    continue
                yield mode + "/" + level, set(pool[:n])


def count_graded(windows, ch):
    sw = {u: r for u, r in windows.items() if r["domain"] == "switchboard"}
    records = read(HERE / "switchboard.json.gz")
    cues = [(u, t) for u, w in sw.items() for t in range(1, len(w["supports"])+1)]
    with (HERE / "dependent.csv").open(encoding="utf8") as f:
        dependent = {(r["id"], int(r["t"])) for r in csv.DictReader(f)}
    require(records.keys() == sw.keys() and len(cues) == 803 and len(dependent) == 313, "Switchboard")
    totals = {key: list(values) for key, values in ch["graded"].items()}
    reps = Counter()
    seen = set()
    for group, chosen in sample(cues, dependent):
        reps[group] += 1
        for u, w in sw.items():
            supports = w["supports"]
            y = w["reference_risk"]["1"]
            n = len(supports)
            mask = 0
            for i, row in enumerate(supports):
                if (u, i+1) in chosen:
                    if len(row) == 1:
                        n = i
                        break
                    mask |= 1 << i
            key = f"{n}/{mask}"
            seen.add((u, key))
            risky = sum(y[1:n+1])
            for m, seq in zip(METHODS, records[u][key], strict=True):
                require(len(seq) == n and set(seq) <= set("SADB"), "Invalid trace")
                stats = totals[group + "/" + m]
                stats[0] += risky
                stats[1] += n - risky
                stats[2] += seq.count("S") + seq.count("A")
                stats[3] += sum(y[i] and v == "S" for i, v in enumerate(seq, 1))
                stats[4] += sum(not y[i] and v == "A" for i, v in enumerate(seq, 1))
    require(len(seen) == sum(map(len, records.values())) and sum(reps.values()) == 552, "Sampling design")
    result = {}
    for group, count in reps.items():
        row = []
        for method in METHODS:
            r, n, d, fs, fa = totals[group + "/" + method]
            require(n == 806 * count, "Non-risky denominator")
            if not row:
                row = [round(r / count, 2), round(257 - r / count, 2)]
            require(r == totals[group + "/pacir"][0], "Matched denominators")
            row.extend(round(100 * a / b, 2) for a, b in ((fs, r), (fa, n), (d, n + r)))
            if group == "self/38.66":
                result[method] = [fs, r, fa, n]
        result[group] = row
    return result


def rerun(windows, all_windows):
    """Use the public SAT engine with both interventions at their first joint exposure."""
    sys.path.insert(0, str(ROOT / "code"))
    from monitor import Fragment, Problem
    from engine_exact_hall import evaluate_prefix
    records = read(HERE.parent / "input_errors" / "public_runs.json.gz")
    joint = read(HERE / "joint.json.gz")
    checked = Counter()
    for uid, window in windows.items():
        for arm, trace in joint[uid].items():
            label = (window["domain"], arm)
            if not all_windows and checked[label]:
                continue
            i, omitted = records[uid]["edits"]["omission"]
            j, other = records[uid]["edits"][arm]
            t = max(i, j)
            width = len(str(window["candidate_count"]))
            names = [str(idx).zfill(width) for idx in range(window["candidate_count"])]
            slots = tuple(f"e{idx}" for idx in range(min(t, len(names))))
            supports = [set(c) for c in window["supports"][:t]]
            supports[i-1].remove(omitted)
            cues = tuple(Fragment(frozenset(names[z] for z in row), frozenset(slots)) for row in supports)
            edges = dict(same=[], different=[])
            rank, ordered = Counter(), []
            for link in window["packets"]:
                created = link["created"]
                tag = f"r{created}:{rank[created]}"
                rank[created] += 1
                if created <= t and created % 2 == 0:
                    ordered.append((tag, link))
            flipped = 0
            for _, e in sorted(ordered):
                pair = (e["left"], e["right"])
                kind = e["kind"]
                if pair == (j, other):
                    kind = arm.removeprefix("false_")
                    require(kind != e["kind"], "Reversal")
                    flipped += 1
                edges[kind].append(pair)
            require(flipped == 1, "Relation missing or duplicated")
            ids = frozenset(names)
            problem = Problem(ids, slots, dict.fromkeys(slots, ids), cues, 1,
                              tuple(edges["same"]), tuple(edges["different"]))
            got = evaluate_prefix(problem, t, scope="occupied_targets").verdict
            require(got == NAME[trace[t-1]], f"Joint replay mismatch at {uid}, {arm}, {t}")
            checked[label] += 1
    print("Joint exposure SAT checks:", sum(checked.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sat", choices=["examples", "all"])
    args = parser.parse_args()
    windows = read(ROOT / "data" / "inputs.json.gz")
    ch = json.loads((HERE / "callhome_aggregates.json").read_bytes())
    actual = {**count_joint(windows, ch), **count_graded(windows, ch)}
    expected = json.loads((HERE / "targets.json").read_bytes())
    require(actual.keys() == expected.keys(), f"Keys: {actual.keys() ^ expected.keys()}")
    for tag, values in actual.items():
        require(values == expected[tag], f"{tag}: {values} != {expected[tag]}")
        print(tag, *values)
    if args.sat:
        rerun(windows, args.sat == "all")
    print("PASS: joint exposure, graded omission and source exclusion")

"""Check the Bayesian implementation and optionally verify a fresh rerun."""

import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import gzip
import itertools
import json
import math
from pathlib import Path
import sys

from exact import GRID, KS, evaluate, partitions, parts
from rerun import (FS, HERE, PARTICLES, SEEDS, frozen_models, infer_batch,
                   read_public, streams)


def cartesian(supports):
    """Independent check by enumerating assignments before grouping partitions."""
    rows = defaultdict(list)
    for assignment in itertools.product(*supports):
        labels = list(dict.fromkeys(assignment))
        p = tuple(sum(1 << i for i, x in enumerate(assignment) if x == label)
                  for label in labels)
        rows[p].append((labels, assignment))
    expected = {}
    for p, choices in rows.items():
        columns = zip(*(labels for labels, _ in choices))
        expected[p] = len(choices), tuple(len(set(c)) for c in columns)
    assert {p: (a, sizes) for p, a, sizes in partitions(supports)} == expected
    ref = next(iter(rows))
    for eta, (risk, pairs, loss) in zip(GRID, evaluate(supports, GRID, ref)):
        mass = Counter()
        for p, choices in rows.items():
            for _, assignment in choices:
                seen = Counter()
                w = 1
                for x in assignment:
                    w *= Fraction(str(eta)) + seen[x]
                    seen[x] += 1
                mass[p] += w
        total = sum(mass.values())
        for k, value in zip(KS, risk):
            numerator = sum(w for p, w in mass.items() if min(expected[p][1]) <= k)
            assert value == float(numerator / total)
        for j, value in enumerate(pairs):
            numerator = sum(mass[p] for p, v in rows.items() if v[0][1][j] == v[0][1][-1])
            assert value == float(numerator / total)
        assert math.isclose(loss, -math.log(float(mass[ref] / total)), abs_tol=2e-14)
    return len(rows)


def check_small():
    assert [len(parts(n)) for n in range(1, 9)] == [1, 2, 5, 15, 52, 203, 877, 4140]
    cases = [
        [[0, 1], [0, 2]],
        [[1, 2], [1, 2], [1, 2, 3]],
        [[3, 4], [4, 3], [3, 4, 5], list(range(3, 10))],
        [[91], [0, 91], [11], [11, 12], [13, 14], [13, 15]],
        [[i] for i in range(1, 9)],
        [[1, 2], [2, 3], [1, 3], [1, 2], [3], [1, 2, 3], [2], [1]],
    ]
    for n in (1, 2, 3):
        cases.extend(itertools.product(([1], [2], [1, 2], [1, 2, 3], [1, 3], [3]), repeat=n))
    assert sum(map(cartesian, cases)) == 799


def check_public(exe):
    data = read_public()
    states = streams()
    policy = json.loads((HERE / "policy.json").read_bytes())
    cases = json.loads((HERE / "checkpoints.json").read_bytes())
    assert len(data) == 2234 and sum(len(r["supports"]) for r in data.values()) == 45294
    assert len({data[key]["domain"] for key in cases}) == 4
    jobs = []
    for key, r in data.items():
        if len(r["supports"]) > 6:
            for i, role in enumerate(r["roles"]):
                if role in "ECP":
                    eta = policy["eta"][str(i)][r["domain"]]
                    assert all((key, eta, s) in states for s in SEEDS)
    for key, test in cases.items():
        r = data[key]
        eta = test["eta"]
        assert r["roles"].index("E") == test["fold"]
        assert policy["eta"][str(test["fold"])][r["domain"]] == eta
        assert evaluate(r["supports"][:6], [eta])[0][0] == test["exact"]
        jobs.extend((key, eta, seed) for seed in SEEDS)
    if exe:
        results = infer_batch(exe.resolve(), jobs, data, states, PARTICLES)
        for (key, _, seed), tail in results.items():
            expected = cases[key]["smc"][str(seed)]
            assert all(math.isclose(x, y, abs_tol=1e-12) for x, y in zip(tail[-1], expected))


def check_scores(rerun):
    """Check original event calibration and both seeds, or check a new CSV as well."""
    sys.path.insert(0, str(FS))
    from calibration import adjust, verdict

    models = frozen_models()
    for k, file in zip(KS, ("scores.csv.gz", "scores-k3.csv.gz", "scores-k5.csv.gz")):
        new = {}
        if rerun:
            with rerun.open(encoding="utf-8", newline="") as stream:
                for row in csv.DictReader(stream):
                    if int(row["k"]) == k:
                        key = row["id"], row["t"]
                        assert key not in new
                        new[key] = row
        with gzip.open(HERE.parent / file, "rt", encoding="utf-8", newline="") as stream:
            n = 0
            for row in csv.DictReader(stream):
                model = models[row["fold"]][str(k)]
                if rerun:
                    other = new.pop((row["id"], row["t"]))
                    assert other["fold"] == row["fold"] and other["y"] == row["y"]
                for seed in ("", "seed2_"):
                    name = "bayes_" + seed
                    raw = float(row[name + "raw"])
                    cal = adjust(raw, model["ab"])
                    assert abs(cal - float(row[name + "cal"])) <= 1e-12
                    assert verdict(cal, model["cuts"]["0.01"]) == row[name + "verdict"]
                    if rerun:
                        assert abs(float(other[seed + "raw"]) - raw) <= 1e-12
                        assert abs(float(other[seed + "cal"]) - cal) <= 1e-12
                        assert other[seed + "verdict"] == row[name + "verdict"]
                n += 1
            assert n == 45294 and not new


def main():
    if not __debug__:
        raise RuntimeError("run without -O")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe", type=Path, help="also rerun eight assignment filters")
    p.add_argument("--rerun", type=Path, help="also compare the full frozen-policy rerun CSV")
    args = p.parse_args()
    check_small()
    check_public(args.exe)
    check_scores(args.rerun)
    print("PASS: 799 exact partitions, four public checkpoints and 135882 event-K rows (two seeds)")
    if args.exe:
        print("PASS: compiled filter checkpoints")
    if args.rerun:
        print("PASS: full public rerun checked against the archived scores")


if __name__ == "__main__":
    main()

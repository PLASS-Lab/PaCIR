"""Recompute both Switchboard diagnostic references and score the same verdicts (S10.3)."""

import argparse
import gzip
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
METHODS = ("PaCIR", "FS+PF", "Bayesian")


def check(flag, label):
    if not flag:
        raise ValueError(label)


def supported_sizes(left, right, common):
    """Exact injective support for the one or two observed speaker blocks."""
    check(left >= 1 and 0 <= common <= min(left, right), "invalid intersection counts")
    if right == 0:
        return (left,)
    # A shared ID cannot go to a block if the other block has no alternative.
    sizes = (left - common * (right == 1), right - common * (left == 1))
    check(min(sizes) > 0, "infeasible scoring partition")
    return sizes


def self_test():
    """Check the count formula against explicit assignments on a tiny universe."""
    sets = [set(x) for n in (1, 2, 3) for x in combinations(range(3), n)]
    for left in sets:
        check(supported_sizes(len(left), 0, 0) == (len(left),), "one block")
        for right in sets:
            pairs = [(x, y) for x in left for y in right if x != y]
            if pairs:
                exact = tuple(len(set(values)) for values in zip(*pairs))
                check(exact == supported_sizes(len(left), len(right), len(left & right)), "two blocks")


def score(calls):
    count = Counter()
    verdicts = Counter()
    risky = Counter()
    errors = {(ref, m, err): set() for ref in "AB" for m in METHODS for err in ("S", "A")}
    for i, call in enumerate(calls):
        check(len(call) >= 2, "ineligible call")
        gap = stopped = False
        for t, (coverage, empty, a, b, predictions) in enumerate(call):
            check(coverage in (0, 1, 2) and empty in (0, 1), "invalid coverage code")
            check(not empty or coverage != 0, "empty set cannot contain the speaker")
            gap |= coverage != 0
            count["events"] += 1
            count["missing"] += int(coverage != 0)
            count["outside"] += int(coverage == 2)
            count["affected"] += int(gap)
            check((a[1] == 0) == (b[1] == 0), "different reference partitions")
            labels = {"A": min(supported_sizes(*a)) == 1, "B": min(supported_sizes(*b)) == 1}
            if stopped or empty:
                check(predictions == ("BBB" if stopped else "EEE"), "invalid stop status")
                check(all(labels.values()), "excluded prefixes must be risky in both references")
                count["after_empty" if stopped else "first_empty"] += 1
                stopped = True
                continue
            count["evaluated"] += 1
            risky.update(labels)
            for m, code in zip(METHODS, predictions, strict=True):
                check(code in ("SAD" if m == "PaCIR" else "SAU"), "unknown prediction")
                verdicts[m, code] += 1
                for ref, risk in labels.items():
                    if code == ("S" if risk else "A"):
                        errors[ref, m, code].add((i, t))
                        if m == "PaCIR" and code == "S":
                            check(gap, "false SAFE without previous or current omission")

    check(len(calls) == 128 and count == {
        "events": 803, "missing": 164, "outside": 21, "affected": 417,
        "first_empty": 2, "after_empty": 7, "evaluated": 794,
    }, "coverage totals")
    check(risky == {"A": 60, "B": 48}, "reference totals")
    check((verdicts["PaCIR", "S"], verdicts["PaCIR", "D"]) == (667, 127), "PaCIR verdicts")
    table = {}
    for ref in "AB":
        table[ref] = {
            m: [len(errors[ref, m, "S"]), risky[ref],
                len(errors[ref, m, "A"]), count["evaluated"] - risky[ref]]
            for m in METHODS
        }
    check(table == {
        "A": {"PaCIR": [15, 60, 0, 734], "FS+PF": [16, 60, 1, 734], "Bayesian": [16, 60, 2, 734]},
        "B": {"PaCIR": [10, 48, 0, 746], "FS+PF": [10, 48, 1, 746], "Bayesian": [10, 48, 2, 746]},
    }, "calls-excluded rows")
    pa = errors["A", "PaCIR", "S"]
    pb = errors["B", "PaCIR", "S"]
    check(len({i for i, _ in pa}) == 7, "affected calls")
    check(pa < errors["A", "FS+PF", "S"] == errors["A", "Bayesian", "S"], "shared errors A")
    check(pb < pa and pb == errors["B", "FS+PF", "S"] == errors["B", "Bayesian", "S"], "shared errors B")
    return {"coverage": dict(count), "errors": table}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="optional destination for coverage and diagnostic counts")
    args = parser.parse_args()
    self_test()
    with gzip.open(HERE / "events.json.gz", "rt", encoding="utf-8") as stream:
        result = score(json.load(stream))
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("PASS S10.3 (calls excluded): 803 events, 794 evaluated, PaCIR false SAFE A 15/60 and B 10/48.")


if __name__ == "__main__":
    main()

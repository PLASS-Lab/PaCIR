"""Deterministic FS+PF checks for Appendix S9. Runs without third-party dependencies."""

from itertools import product
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibration as cal
from pf import project, risks
from replay import (
    inputs,
    load_json,
    estimate,
    pair_counts,
    pair_results,
    train,
    FOLDS,
    KS,
)


def check(ok, message):
    if not ok:
        raise ArithmeticError(message)


def assignment_oracle():
    """Test every nonempty mask over three identifiers in up to three blocks."""
    for n in (1, 2, 3):
        for masks in product(range(1, 8), repeat=n):
            assignments = [
                a
                for a in product((1, 2, 4), repeat=n)
                if len(set(a)) == n
                and all(v & mask for v, mask in zip(a, masks, strict=True))
            ]
            expected = None
            if assignments:
                available = tuple(
                    sum(set(values)) for values in zip(*assignments, strict=True)
                )
                forced = 7
                for a in assignments:
                    forced &= sum(a)
                expected = available, forced, min(map(int.bit_count, available))
            check(project(masks) == expected, ("assignment", masks))

    # With equal weights, only the one-block partition is risky at K=1.
    check(
        risks([[0, 1], [0, 2]], [0.0] * 16, 1, 17)[1] == [0.5, 1.0, 1.0],
        "two partitions",
    )


def policy_oracle():
    """Compare search with brute-force cutoffs and check the slope constraint."""
    rows = [
        (0.05, False),
        (0.2, True),
        (0.2, False),
        (0.8, False),
        (0.9, True),
        (0.99, True),
    ]
    cand = sorted({x for x, y in rows})
    opts = []
    for a in [-1] + cand:
        for b in cand + [2]:
            if a >= b:
                continue
            fn = sum(y and p <= a for p, y in rows)
            fp = sum(not y and p >= b for p, y in rows)
            if fn <= 1 and fp <= 1:
                opts.append((-sum(p <= a or p >= b for p, y in rows), fn, fp, a, -b))
    v = cal.choose(rows, 0.34)
    check(
        min(opts)
        == (-v["decisions"], v["false_safe"], v["false_alarm"], v["a"], -v["b"]),
        "cutoff search",
    )
    check(cal.fit([(0.1, 1), (0.9, 0)] * 10)[0] == 0.0, "constrained calibration")
    check(cal.fit(rows)[0] > 0.0, "positive slope")


def main():
    assignment_oracle()
    policy_oracle()
    data = inputs()
    counts = {i: pair_counts(w) for i, w in data.items()}
    models = load_json("models.json")
    shared = load_json("../evaluation.json")["fs"]
    control = load_json("checks.json")
    for f in FOLDS:
        model = models[f]
        check(model["tau"] == 2, ("temperature", f))
        for k in KS:
            event = model["event"][k]
            check(shared[f][k]["ab"] == event["ab"], ("calibration", f, k))
            for r, c in event["cuts"].items():
                check(
                    shared[f][k]["cut"][r] == [c["a"], c["b"]], ("thresholds", f, k, r)
                )
        for d, table in train(data, counts, f).items():
            check(
                all(
                    math.isclose(x, y, abs_tol=1e-12)
                    for x, y in zip(table, model["theta"][d], strict=True)
                ),
                ("fit", f, d),
            )
    print("Source roles and FS tables verified for 2234 public windows and six folds.")
    totals = dict(
        pair_results(data, counts, models, control["pair_restricted_contribution"])
    )
    for label, brier, ece in [
        ("raw", 0.20884, 0.00561),
        ("adjusted", 0.20944, 0.00925),
    ]:
        q = totals[label]
        check((q["n"], q["positive"]) == (589869, 280846), ("pair totals", label))
        check(
            (round(q["brier"], 5), round(q["ece"], 5)) == (brier, ece),
            ("diagnostic", label),
        )
    print("Pair diagnostic verified with recorded CallHome aggregate contributions.")
    for name, expected in control["public_sample"].items():
        model = models[str(data[name]["roles"].index("E"))]
        results = estimate(data, [name], model["theta"], model["tau"], map, both=True)[
            name
        ]
        for sequence, seed in zip(results, ("raw", "seed2_raw"), strict=True):
            for j, k in enumerate(KS):
                ref = expected[seed][k]
                check(
                    all(
                        math.isclose(p[j], x, abs_tol=1e-12, rel_tol=1e-10)
                        for p, x in zip(sequence, ref, strict=True)
                    ),
                    ("replay", name, seed, k),
                )
    print("FS+PF PASS: four public windows, both seeds, K = 1, 3, 5.")


if __name__ == "__main__":
    main()

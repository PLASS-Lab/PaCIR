"""Recompute the Section S9 FS+PF comparison from the public cohort."""

from pathlib import Path
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import argparse
import csv
import gzip
import json
import math

import calibration as cal
from pf import binid, risks, support

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
KS = ("1", "3", "5")
DOMAINS = ("attack", "irc", "switchboard", "tab")
FOLDS = tuple(str(i) for i in range(6))


def load_csv(name):
    with (HERE / name).open(encoding="utf8", newline="") as fh:
        data = list(csv.DictReader(fh))
    result = {r["id"]: r for r in data}
    if len(result) != len(data):
        raise ValueError("Duplicate window ID")
    return result


def load_json(name):
    return json.loads((HERE / name).read_bytes())


def inputs():
    """Check the frozen split before looking up labels for fitting."""
    with gzip.open(ROOT / "data/inputs.json.gz", "rt", encoding="utf8") as src:
        data = json.load(src)
    roles = load_csv("splits.csv")
    components = load_csv("components.csv")
    streams = load_csv("streams.csv")
    if len(data) != 2234 or not (
        data.keys() == components.keys() == roles.keys() == streams.keys()
    ):
        raise ValueError("Unexpected public cohort")
    if sum(len(d["supports"]) for d in data.values()) != 45294:
        raise ValueError("Unexpected public event count")
    seen = {}
    for name, w in sorted(data.items()):
        row = roles[name]
        role = row["roles"]
        if (
            len(role) != 6
            or role.count("E") != 1
            or role.index("E") != int(row["outer"])
            or set(role) - set("EFTCP-")
            or w["domain"] != row["domain"]
        ):
            raise ValueError(f"Bad assignment for {name}")
        # Both ATT&CK endpoints, or a single joined component repeated twice.
        for f, code in enumerate(role):
            if code == "-":
                continue
            for col in ("component_a", "component_b"):
                key = (f, components[name][col])
                if seen.setdefault(key, code) != code:
                    raise ValueError("A source crosses active roles")
        w["roles"] = role
        w["streams"] = tuple(
            int(streams[name]["run" + seed]) for seed in ("1729", "2718")
        )
    return data


def pair_counts(window):
    """Each unordered pair contributes once. Cell 16 is structural disjointness."""
    sets = list(map(support, window["supports"]))
    z = window["reference_partition"]
    counts = Counter()
    for j, second in enumerate(sets):
        for i, first in enumerate(sets[:j]):
            c = binid(first, second)
            y = int(z[i] == z[j])
            if c is None and y:
                raise ValueError("Infeasible reference partition")
            counts[16 if c is None else c, y] += 1
    return counts


def role(data, f, code):
    return [i for i, w in sorted(data.items()) if w["roles"][int(f)] == code]


def train(data, counts, f):
    """Compute the 16 smoothed log-odds per domain using fitting pairs only."""
    bins = {d: Counter() for d in DOMAINS}
    for i in role(data, f, "F"):
        bins[data[i]["domain"]].update(counts[i])
    return {
        d: [math.log((b[c, 1] + 1) / (b[c, 0] + 1)) for c in range(16)]
        for d, b in bins.items()
    }


def pair_results(data, counts, models, restricted=None):
    """Evaluate a separate pair calibration diagnostic without changing the PF."""
    for mode in ("raw", "adjusted"):
        extra = restricted[mode] if restricted else {}
        n = extra.get("n", 0)
        pos = extra.get("positive", 0)
        sq = extra.get("squared_error", 0.0)
        residual = extra.get("bin_residuals", [0.0] * 10).copy()
        for f, m in models.items():
            a, b = m["pair_ab"]
            for name in role(data, f, "E"):
                theta = m["theta"][data[name]["domain"]]
                for (c, y), num in counts[name].items():
                    p = (
                        0.0
                        if c == 16
                        else cal.sigmoid(
                            theta[c] if mode == "raw" else a * theta[c] + b
                        )
                    )
                    pos += y * num
                    n += num
                    sq += num * (p - y) ** 2
                    residual[min(9, int(p * 10))] += num * (p - y)
        yield (
            mode,
            dict(
                n=n, positive=pos, brier=sq / n, ece=math.fsum(map(abs, residual)) / n
            ),
        )


def infer(args):
    name, sets, theta, tau, streams = args
    return name, [risks(sets, theta, tau, s) for s in streams]


def estimate(data, names, theta, tau, mapper, both=False):
    """Send only each window's candidates, parameters and RNG streams to the filter."""

    def jobs():
        for i in names:
            w = data[i]
            yield (
                i,
                w["supports"],
                theta[w["domain"]],
                tau,
                w["streams"][: 2 if both else 1],
            )

    return dict(mapper(infer, jobs()))


def labels(data, i, k):
    # Public reference vectors include a leading empty-prefix label.
    return data[i]["reference_risk"][k][1:]


def refit(data, counts, f, theta, mapper):
    """Fit an independent four-domain variant on the original role assignments."""
    tuning = role(data, f, "T")
    losses = {}
    for tau in (2, 1, 4):
        result = estimate(data, tuning, theta, tau, mapper)
        losses[tau] = math.fsum(
            (p[0] - y) ** 2
            for i in tuning
            for p, y in zip(result[i][0], labels(data, i, "1"), strict=True)
        )
    tau = min(losses, key=losses.get)
    calibrate = role(data, f, "C")
    select = role(data, f, "P")
    preds = estimate(data, calibrate + select, theta, tau, mapper)
    event = {}
    for j, k in enumerate(KS):

        def rows(ids):
            return [
                (p[j], y)
                for i in ids
                for p, y in zip(preds[i][0], labels(data, i, k), strict=True)
            ]

        ab = cal.fit(rows(calibrate))
        policies = [(cal.adjust(p, ab), y) for p, y in rows(select)]
        event[k] = dict(
            ab=ab, cuts={str(t): cal.choose(policies, t) for t in cal.TARGETS}
        )
    diag = Counter()
    for i in calibrate:
        for (c, y), num in counts[i].items():
            if c < 16:
                diag[theta[data[i]["domain"]][c], y] += num
    return dict(theta=theta, tau=tau, event=event, pair_ab=cal.fit_logistic(diag))


def evaluate(data, mapper, fit_public=False):
    counts = {i: pair_counts(w) for i, w in data.items()}
    models = load_json("models.json")
    tallies = {k: Counter() for k in KS}
    for f in FOLDS:
        theta = train(data, counts, f)
        if fit_public:
            models[f] = refit(data, counts, f, theta, mapper)
        m = models[f]
        out = estimate(data, role(data, f, "E"), theta, m["tau"], mapper, both=True)
        for i, (primary, replicate) in out.items():
            for j, k in enumerate(KS):
                model = m["event"][k]
                policy = model["cuts"]["0.01"]
                t = tallies[k]
                for x, z, y in zip(primary, replicate, labels(data, i, k), strict=True):
                    p = cal.adjust(x[j], model["ab"])
                    q = cal.adjust(z[j], model["ab"])
                    first = cal.verdict(p, policy)
                    t["events"] += 1
                    t["risky"] += int(y)
                    t["false_safe"] += int(first == "SAFE" and y)
                    t["false_alarm"] += int(first == "ALERT" and not y)
                    t["seed_changes"] += int(first != cal.verdict(q, policy))
                    t["squared_error"] += (x[j] - y) ** 2
                    t["calibrated_squared_error"] += (p - y) ** 2
                    t["decided"] += int(first != "ABSTAIN")
        print("Completed outer fold", f, flush=True)
    print(
        json.dumps(
            dict(
                public_events=tallies,
                public_pairs=dict(pair_results(data, counts, models)),
                tau=[models[f]["tau"] for f in FOLDS],
            ),
            indent=2,
        )
    )
    if not fit_public:
        for k, ref in load_json("checks.json")["public_evaluation"].items():
            for key, value in ref.items():
                if not math.isclose(
                    value, tallies[k][key], rel_tol=1e-10, abs_tol=1e-10
                ):
                    raise ArithmeticError((k, key, value, tallies[k][key]))
        print("Public FS+PF replay PASS")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--refit",
        action="store_true",
        help="Refit temperatures, event and pair calibration and cutoffs using only public domains.",
    )
    p.add_argument(
        "--workers", type=int, default=1, help="Number of concurrent filter processes."
    )
    args = p.parse_args()
    windows = inputs()
    if args.workers == 1:
        evaluate(windows, map, args.refit)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            evaluate(windows, pool.map, args.refit)

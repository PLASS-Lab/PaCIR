"""Rerun the exploratory Bayesian S9 comparison on the four public input domains."""

import argparse
import csv
import gzip
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

from exact import GRID, KS, evaluate

HERE = Path(__file__).resolve().parent
FS = HERE.parent / "fs"
INPUTS = HERE.parents[2] / "data" / "inputs.json.gz"
SEEDS = (1729, 2718)
PARTICLES = 4096
TARGETS = (0.005, 0.01, 0.02, 0.05)


def read_public():
    with gzip.open(INPUTS, "rt", encoding="utf-8") as stream:
        records = json.load(stream)
    with (FS / "splits.csv").open(encoding="utf-8", newline="") as stream:
        splits = {r["id"]: r for r in csv.DictReader(stream)}
    if records.keys() != splits.keys():
        raise ValueError("public data and split identifiers differ")
    for key, row in records.items():
        split = splits[key]
        roles = split["roles"]
        if (split["domain"] != row["domain"] or len(roles) != 6 or
                roles.count("E") != 1 or roles.index("E") != int(split["outer"])):
            raise ValueError(f"invalid split for {key}")
        row["roles"] = roles
        # Densify the public candidate IDs in their original order.
        used = sorted({v for group in row["supports"] for v in group})
        ids = {v: i for i, v in enumerate(used)}
        row["supports"] = [[ids[v] for v in group] for group in row["supports"]]
    return records


def streams():
    with (HERE / "streams.csv").open(encoding="ascii", newline="") as f:
        return {(r["id"], float(r["eta"]), s): int(r[f"seed{s}"])
                for r in csv.DictReader(f) for s in SEEDS}


def infer_batch(exe, jobs, records, states, particles):
    """Only candidate sets and PRNG states enter the assignment filter."""
    lines = []
    for key, eta, seed in jobs:
        encoded = [",".join(map(str, group)) for group in records[key]["supports"]]
        lines.append("|".join([str(particles), str(states[key, eta, seed]), str(eta), *encoded]))
    res = subprocess.run([str(exe)], input="\n".join(lines) + "\n", encoding="ascii",
                         capture_output=True, check=True, timeout=120,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if len(res.stdout.splitlines()) != len(jobs):
        raise RuntimeError("incomplete filter output")
    curves = {}
    for job, line in zip(jobs, res.stdout.splitlines()):
        sec, rss, text = line.split("|")
        if float(sec) > 120 or int(rss) > 768 * 2**20:
            raise RuntimeError(f"filter resource limit exceeded at {job}")
        rows = text.split(";")
        assert len(rows) == len(records[job[0]]["supports"])
        tail = []
        for i, vector in enumerate(rows[6:], 6):
            p1, p3, p5, ess, *pairs = map(float, vector.split(","))
            assert 0 <= p1 <= p3 <= p5 <= 1.00000001 and len(pairs) == i
            assert 0.999 <= ess <= particles * 1.00001
            tail.append([p1, p3, p5])
        curves[job] = tail
    return curves


def exact_prefixes(records):
    losses = {}
    head = {}
    for key, r in records.items():
        n = min(len(r["supports"]), 6)
        ref = {}
        if "F" in r["roles"]:
            for i, z in enumerate(r["reference_partition"][:n]):
                ref[z] = ref.get(z, 0) | (1 << i)
        values = [evaluate(r["supports"][:t], GRID,
                           tuple(ref.values()) if t == n and ref else None)
                  for t in range(1, n + 1)]
        if ref:
            losses[key] = [v[2] for v in values[-1]]
        for j, eta in enumerate(GRID):
            head[key, eta] = [v[j][0] for v in values]
    chosen = {}
    for fold in range(6):
        chosen[str(fold)] = {}
        for domain in sorted({r["domain"] for r in records.values()}):
            ids = [key for key, r in records.items()
                   if r["domain"] == domain and r["roles"][fold] == "F"]
            avg = {e: math.fsum(losses[key][i] for key in ids) / len(ids)
                   for i, e in enumerate(GRID)}
            chosen[str(fold)][domain] = min(avg, key=lambda e: (avg[e], abs(math.log10(e)), e))
    return head, chosen


def frozen_models():
    """Restore pooled parameters without using any held-out labels."""
    params = json.loads((HERE.parent / "evaluation.json").read_bytes())["bayes"]
    return {
        i: {
            k: {"ab": model["ab"],
                "cuts": {r: {"a": a, "b": b} for r, (a, b) in model["cut"].items()}}
            for k, model in models.items()
        }
        for i, models in params.items()
    }


def predict(records, exe, workers, particles, refit):
    head, etas = exact_prefixes(records)
    policy = json.loads((HERE / "policy.json").read_bytes())
    if etas != policy["eta"]:
        raise ValueError("eta fit differs from the archived public-domain fits")
    states = streams()
    jobs = set()
    model_eta = {}
    for key, r in records.items():
        for fold, role in enumerate(r["roles"]):
            if role == "E" or (refit and role in "CP"):
                eta = etas[str(fold)][r["domain"]]
                model_eta[key, fold] = eta
                if len(r["supports"]) > 6:
                    for seed in SEEDS if role == "E" else SEEDS[:1]:
                        jobs.add((key, eta, seed))
    jobs = sorted(jobs)
    chunks = [jobs[i:i + 16] for i in range(0, len(jobs), 16)]
    tail = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for batch in pool.map(lambda batch: infer_batch(exe, batch, records, states, particles), chunks):
            tail.update(batch)

    def curve(key, fold, seed):
        eta = model_eta[key, fold]
        return head[key, eta] + tail.get((key, eta, seed), [])

    def events(fold, role, seed):
        for key, row in records.items():
            if row["roles"][fold] == role:
                probabilities = curve(key, fold, seed)
                assert len(probabilities) == len(row["supports"])
                for t, probs in enumerate(probabilities, start=1):
                    for k, p in zip(KS, probs):
                        yield key, t, k, int(row["reference_risk"][str(k)][t]), p

    # Refit uses only public calibration and policy windows. Frozen scoring
    # retains the original pooled parameters from all five domains.
    sys.path.insert(0, str(FS))
    from calibration import adjust, choose, fit, verdict

    models = frozen_models()
    if refit:
        models = {}
        for i in range(6):
            models[str(i)] = {}
            cal = list(events(i, "C", SEEDS[0]))
            dev = list(events(i, "P", SEEDS[0]))
            for k in KS:
                ab = fit([(p, y) for _, _, j, y, p in cal if j == k])
                pts = [(adjust(p, ab), y) for _, _, j, y, p in dev if j == k]
                cuts = {str(a): choose(pts, a) for a in TARGETS}
                models[str(i)][str(k)] = {"ab": ab, "cuts": cuts}

    for i in range(6):
        for a, b in zip(*(events(i, "E", s) for s in SEEDS), strict=True):
            assert a[:4] == b[:4]
            key, t, k, y, raw = a
            model = models[str(i)][str(k)]
            q, q2 = [adjust(v, model["ab"]) for v in [raw, b[-1]]]
            cut = model["cuts"]["0.01"]
            yield (key, t, i, k, y, model_eta[key, i], raw, q, verdict(q, cut),
                   b[-1], q2, verdict(q2, cut))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True, help="compiled bayes_smc executable")
    parser.add_argument("--output", type=Path, required=True, help="new CSV path")
    parser.add_argument("--workers", type=int, default=min(7, os.cpu_count() or 1))
    parser.add_argument("--particles", type=int, choices=[4096, 16384], default=4096)
    parser.add_argument("--refit", action="store_true", help="refit calibration and cuts on four domains")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("run without -O")
    if not args.exe.is_file() or args.output.exists() or args.workers < 1:
        parser.error("specify a built executable, a new output file and positive worker count")
    results = list(predict(read_public(), args.exe.resolve(), args.workers, args.particles, args.refit))
    assert len(results) == 45294 * len(KS)
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow("id t fold k y eta raw cal verdict seed2_raw seed2_cal seed2_verdict".split())
        writer.writerows(results)
    print("public evaluation:", len(results), "rows;",
          "four-domain refit" if args.refit else "frozen calibration", args.particles, "particles")


if __name__ == "__main__":
    main()

"""Reconstruct the paired comparison, calibration, target grid and review replay."""
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "data"
MODELS = ("fs", "bayes")
TARGETS = ("0.005", "0.01", "0.02", "0.05")


def require(ok, description):
    if not ok:
        raise ValueError(description)


def read(path):
    return json.loads(path.read_bytes())


def load():
    windows = json.loads(gzip.decompress((DATA / "inputs.json.gz").read_bytes()))
    withheld, partial = {}, {}
    with gzip.open(DATA / "relations-k1.jsonl.gz", "rt", encoding="utf8") as src:
        for line in src:
            d = json.loads(line)
            if d["condition"] == "none":
                withheld[d["id"]] = [x["verdict"] for x in d["records"]]
            elif d["condition"] == "even-immediate":
                partial[d["id"]] = d["records"]
    require(len(windows) == 2234 and len(withheld) == len(partial) == 2298, "Window counts")
    return windows, withheld, partial


def decide(score, cut):
    lo, hi = cut
    require(lo < hi, "Cutoff order")
    return "SAFE" if score <= lo else "ALERT" if score >= hi else "ABSTAIN"


def add(c, row, k, params, pacir):
    y, t = int(row["y"]), int(row["t"])
    group = "early" if t <= 6 else "late"
    c["total"] += 1
    c["risky"] += y
    c[group] += 1
    c[group + "/risk"] += y
    for model in MODELS:
        p = params[model][row["fold"]][str(k)]
        verdicts = []
        for seed in ("", "seed2_"):
            key = model + "_" + seed
            x = float(row[key + "raw"])
            q = float(row[key + "cal"])
            require(0 <= x <= 1 and 0 <= q <= 1, "Score outside unit interval")
            z = max(1e-6, min(1 - 1e-6, x))
            a, b = p["ab"]
            qfit = 1 / (1 + math.exp(-a * math.log(z / (1 - z)) - b))
            require(abs(qfit - q) < 1e-11, "Logistic score mismatch")
            # Use stored, unrounded calibrated scores at tied cutoffs.
            verdict = decide(q, p["cut"]["0.01"])
            require(verdict == row[key + "verdict"], "Primary decision disagrees")
            verdicts.append(verdict)
        require(set(verdicts) != {"SAFE", "ALERT"}, "Direct SAFE/ALERT switch")
        c[model + "/seed"] += verdicts[0] != verdicts[1]
        for kind in ("raw", "cal"):
            x = float(row[model + "_" + kind])
            tag = model + "/" + kind
            c[tag + "/sq"] += (x - y) ** 2
            c[tag + "/bin" + str(min(9, int(10 * x)))] += x - y
        for target in TARGETS:
            v = decide(float(row[model + "_cal"]), p["cut"][target])
            for scope in ((target, group) if target == "0.01" else (target,)):
                tag = model + "/" + scope
                c[tag + "/D"] += v != "ABSTAIN"
                c[tag + "/FS"] += v == "SAFE" and y == 1
                c[tag + "/FA"] += v == "ALERT" and y == 0
        if k == 1:
            v = verdicts[0]
            if pacir in ("SAFE", "ALERT"):
                require(v == pacir, "Disagreement on a PaCIR decision")
            if pacir == "DEFER":
                c[model + "/extra"] += v != "ABSTAIN"
                c[model + "/safe"] += v == "SAFE"
                c[model + "/miss"] += v == "SAFE" and y == 1
                c[model + "/alarm"] += v == "ALERT" and y == 0


def review_key(uid, order, values):
    tie = hashlib.sha256(("budget-r1-0|" + uid).encode()).digest()
    return values[order], tie


def queue_row(uid, smallest, a, b, partial):
    entry = partial[uid][-1]
    return dict(fixed=0, smallest=smallest, fs=-a, bayes=-b,
                count=entry["approved_relations"], verdict=entry["verdict"])


SCOPES = {"all": ("attack", "tab", "switchboard", "callhome", "irc"),
          "observed": ("switchboard", "callhome", "irc"), "calls": ("switchboard", "callhome")}
ORDERS = ("fixed", "smallest", "fs", "bayes")


def replay(candidates, costs):
    # Merge the restricted corpus at the level of counts per selected queue.
    targets = {"all": 230, "observed": 124, "calls": 19, "relations": 2810}
    results = {}
    for scope, cap in targets.items():
        pool = {i: r for i, r in candidates.items() if r["domain"] in SCOPES.get(scope, SCOPES["all"])}
        for order in ORDERS:
            missing = Counter(costs[scope + "/" + order])
            result = missing.copy()
            for uid in sorted(pool, key=lambda i: review_key(i, order, pool[i])):
                a = pool[uid]
                if (result["cost"] + a["count"] > cap if scope == "relations" else result["n"] >= cap):
                    break
                result["n"] += 1
                result["cost"] += a["count"]
                result[a["verdict"]] += 1
            require(result["n"] == sum(result[v] for v in ("ALERT", "SAFE", "DEFER")), "Review outcomes")
            results[scope + "/" + order] = [len(pool) + missing["queue"], result["n"],
                                             result["cost"], result["SAFE"], result["ALERT"]]
    return results

def evaluate():
    windows, withheld, partial = load()
    params = read(HERE / "evaluation.json")
    aggregates = read(HERE / "callhome_aggregates.json")
    review = {}
    result = {}
    for k in [1, 3, 5]:
        domains = defaultdict(Counter)
        seen = set()
        name = "scores.csv.gz" if k == 1 else f"scores-k{k}.csv.gz"
        with gzip.open(HERE / name, "rt", encoding="utf8") as src:
            for row in csv.DictReader(src):
                uid, t = row["id"], int(row["t"])
                w = windows[uid]
                require(1 <= t <= len(w["supports"]) and (uid, t) not in seen, "Duplicate or invalid position")
                seen.add((uid, t))
                require(int(row["y"]) == w["reference_risk"][str(k)][t], "Original risk label")
                out = withheld[uid][t-1]
                add(domains[w["domain"]], row, k, params, out)
                if k == 1 and t == len(withheld[uid]) and out == "DEFER":
                    review[uid] = dict(queue_row(uid, min(map(len, w["supports"])),
                                       float(row["fs_cal"]), float(row["bayes_cal"]), partial),
                                       domain=w["domain"])
        require(len(seen) == 45294, "Public rows")
        domains["callhome"].update(aggregates["event"][str(k)])
        c = Counter()
        for values in domains.values():
            c.update(values)  # Signed residuals must survive merging.
        require(c["total"] == 45554, "All domains")
        if k == 1:
            for domain, counts in {**domains, "all": c, "early": c, "late": c}.items():
                subgroup = domain in ("early", "late")
                nr = counts[domain + "/risk" if subgroup else "risky"]
                scope = domain if subgroup else "0.01"
                result[domain] = [nr, counts[domain if subgroup else "total"] - nr] + [
                    counts[f"{m}/{scope}/{v}"] for m in MODELS for v in ("D", "FS", "FA")]
            for m in MODELS:
                extra, safe, miss, alarm = [c[m + "/" + i] for i in ("extra", "safe", "miss", "alarm")]
                result[m + "/deferred"] = [extra - miss - alarm, miss + alarm, safe, miss]
        for m in MODELS:
            def ece(tag):
                return sum(abs(c[f"{m}/{tag}/bin{i}"]) for i in range(10)) / c["total"]
            vals = [c[m + "/" + kind + "/sq"] / c["total"] for kind in ("raw", "cal")]
            result[f"{m}/K{k}"] = [round(v, 4) for v in vals + [ece("raw"), ece("cal")]] + [c[m + "/seed"]]
        for target in TARGETS:
            result[f"K{k}/{target}"] = [round(100 * c[f"{m}/{target}/{v}"] / n, 2)
                                         for m in MODELS for v, n in (("D", c["total"]), ("FS", c["risky"]),
                                                                      ("FA", c["total"] - c["risky"]))]
    result.update(replay(review, aggregates["priority"]))
    count = Counter(partial[u][i]["verdict"] for u, seq in withheld.items()
                    for i, v in enumerate(seq) if v == "DEFER")
    result["partial_after_defer"] = [sum(count.values()), count["SAFE"], count["ALERT"], count["DEFER"]]
    return result


if __name__ == "__main__":
    actual = evaluate()
    expected = read(HERE / "targets.json")
    require(actual.keys() == expected.keys(), "Output keys")
    for tag, values in actual.items():
        require(values == expected[tag], f"{tag}: {values} != {expected[tag]}")
        print(tag, *values)
    print("PASS: paired decisions, calibration, operating points and review budgets")

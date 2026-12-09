"""Rebuild Supplementary Tables S17-S19 with the released IRC records."""
import argparse
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "code"))
from irc_metrics import fixed_partition

THRESHOLDS = (1, 3, 5)
DEFINITE = {"SAFE", "ALERT"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def by_file(data):
    """Pair both saved verdicts with independently reconstructed reference risk."""
    tasks = {}
    for task in data["risks"]:
        key = (task["window"], task["k"], task["method"])
        check(key not in tasks, f"Duplicate recorded arm: {key}")
        tasks[key] = task["records"]
    counts = defaultdict(Counter)
    for window in data["windows"]:
        supports = window["supports"]
        for k in THRESHOLDS:
            for method in ("dla", "pacir"):
                records = tasks[window["id"], k, method]
                check(len(records) == len(supports),
                      f"Invalid arm length: {window['id']} {method} {k}")
                # DLA stores t; the PaCIR archive stores records in prefix order.
                for position, rec in enumerate(records, start=1):
                    if method == "dla" or "t" in rec:
                        check(rec["t"] == position, "Out-of-order prefix record")
        for t in range(1, len(supports) + 1):
            ref, cause = fixed_partition(supports[:t], window["reference"][:t])
            check(bool(ref) and cause is None, "Infeasible reference partition")
            owners = window["predicted"][:t]
            missing = None in owners
            proposed = None if missing else fixed_partition(supports[:t], owners)[0]
            for k in THRESHOLDS:
                truth = "ALERT" if min(ref) <= k else "SAFE"
                dla = tasks[window["id"], k, "dla"][t - 1]["verdict"]
                pacir = tasks[window["id"], k, "pacir"][t - 1]["verdict"]
                if missing:
                    predicted = "NOT_EVALUATED"
                elif proposed is None:
                    predicted = "INVALID_PARTITION"
                else:
                    predicted = "ALERT" if min(proposed) <= k else "SAFE"
                check(dla == predicted, "DLA verdict differs from recomputed fixed-partition risk")
                check(pacir in (truth, "DEFER"), "Unexpected PaCIR verdict on archived cohort")
                c = counts[window["file"], k]
                c["N"] += 1
                c["P"] += pacir in DEFINITE
                c["missing"] += missing
                c["infeasible"] += not missing and proposed is None
                if dla in DEFINITE:
                    c["F"] += 1
                    c["paired_P"] += pacir in DEFINITE
                    c["reference_risky"] += truth == "ALERT"
                    c["false_safe"] += dla == "SAFE" and truth == "ALERT"
                    c["false_alert"] += dla == "ALERT" and truth == "SAFE"
                    c["errors"] += dla != truth
                    c["defer_wrong"] += pacir == "DEFER" and dla != truth
                    c["defer_correct"] += pacir == "DEFER" and dla == truth
    return counts


def printed_file_row(counters):
    n, f = counters[0]["N"], counters[0]["F"]
    check(all((c["N"], c["F"]) == (n, f) for c in counters), "Cohort changes with K")
    return [n, f] + [[c[key] for c in counters] for key in ("P", "paired_P", "errors")]


def report(data):
    counts = by_file(data)
    ids = sorted(f["id"] for f in data["files"])
    totals = {k: sum((counts[i, k] for i in ids), Counter()) for k in THRESHOLDS}
    common, limits = {}, {}
    for k, c in totals.items():
        positives = c["reference_risky"]
        negatives = c["F"] - positives
        common[str(k)] = [
            positives, negatives, c["false_safe"], round(100 * c["false_safe"] / positives, 2),
            c["false_alert"], round(100 * c["false_alert"] / negatives, 2),
            c["paired_P"], round(100 * c["paired_P"] / c["F"], 2),
        ]
        rates = [(c["errors"] - counts[i, k]["errors"]) / (c["F"] - counts[i, k]["F"])
                 for i in ids]
        limits[str(k)] = [round(100 * min(rates), 2), round(100 * max(rates), 2)]
    return {
        "S17": common,
        "S18": {i: printed_file_row([counts[i, k] for k in THRESHOLDS]) for i in ids},
        "S19": {i: printed_file_row([totals[k] - counts[i, k] for k in THRESHOLDS]) for i in ids},
        "leave_out_range_percent": limits,
        "paired_deferrals_wrong_correct": {str(k): [c["defer_wrong"], c["defer_correct"]]
                                             for k, c in totals.items()},
        "all_feasible_missing_infeasible": {str(k): [c["N"], c["F"], c["missing"], c["infeasible"]]
                                             for k, c in totals.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="optional destination for all reconstructed cells")
    args = parser.parse_args()
    with gzip.open(ROOT / "data" / "irc.json.gz", "rt", encoding="utf-8") as stream:
        result = report(json.load(stream))
    expected = json.loads((HERE / "reported.json").read_text(encoding="utf-8"))
    for key in expected:
        check(result.get(key) == expected[key], f"Mismatch against the manuscript: {key}")
    check(result.keys() == expected.keys(), "Mismatch in reference table inventory")
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    omitted = result["S19"]["f04"]
    print(f"PASS S17-S19: 3 thresholds, 10 files, 10 omissions. K=1 without f04: {omitted[-1][0]}/{omitted[1]}.")

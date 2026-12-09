"""Recalculate Tables 7, S11 and S12 from cohort-level recorded distributions."""

from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
ARMS = ("iterative", "witness")
METRICS = ("wall_seconds", "nonrisk_seconds", "peak_MiB")

# Printed cells in Tables 7, S11 and S12 (iterative, witness).
TARGETS = {
    "synthetic_final": (60, 60, "0.244 0.0010 34.8", "0.283 0.0478 38.6"),
    "selected_corpus": (198, 198, "0.335 0.0162 45.5", "1.869 1.5313 221.5"),
    "prior_stops": (5, 5, "0.514 0.2849 36.0", "0.295 0.0613 35.6"),
    "control_sat": (6, 6, "0.233 0.00060 34.2", "0.247 0.00735 34.9"),
    "control_unsat": (2, 2, "4.144 3.90527 38.7", "0.229 0.00724 35.4"),
    "corpus_diagnostic": (1, 1, "0.332 0.01477 44.2", "1.580 1.253 191.2"),
    "synthetic_stream": (55, 60, "0.622 0.046 37.6", "2.444 1.861 41.7"),
    "corpus_stream": (95, 6, "3.387 0.454 66.1", "9.775 2.278 182.8"),
}


def check(condition, description):
    if not condition:
        raise ValueError(description)


def expand(bins):
    return [value for value, count in bins for _ in range(count)]


def main():
    with gzip.open(HERE / "recorded_marginals.json.gz", "rt") as file:
        archive = json.load(file)
    totals = Counter()
    for group, (done_i, done_w, target_i, target_w) in TARGETS.items():
        outcomes = archive["paired_outcomes"][group]
        planned = sum(count for _, _, count in outcomes)
        stream = group.endswith("_stream")
        totals["whole-window" if stream else "standalone"] += planned
        if not stream:
            check(all(a == b and a in ("SAT", "UNSAT") for a, b, _ in outcomes), group)
        print(f"{group}, {planned} pairs")
        for index, (arm, target_count, target) in enumerate(zip(ARMS, (done_i, done_w), (target_i, target_w))):
            complete = sum(row[2] for row in outcomes if row[index] != "UNKNOWN")
            check(complete == target_count, f"{group} {arm} completion")
            computed = []
            for metric, display in zip(METRICS, target.split()):
                values = expand(archive["metrics"][group][arm][metric])
                expected_n = complete if metric == "nonrisk_seconds" else planned
                check(len(values) == expected_n, f"{group} {arm} {metric} denominator")
                value = median(values) / archive["unit_scales"][metric]
                # Historical tables round halfway values to even. The archive preserves
                # finer resolution than each printed cell.
                digits = len(display.split(".")[1])
                observed = f"{value:.{digits}f}"
                check(observed == display, f"{group} {arm} {metric}: {observed} vs {display}")
                computed.append(observed)
            print(f"  {arm}: {complete}/{planned}; wall s, non-risk s, peak MiB = {', '.join(computed)}")
    check(totals == {"standalone": 272, "whole-window": 155}, "panel totals")
    first_three = sum(sum(r[-1] for r in archive["paired_outcomes"][g])
                      for g in ("synthetic_final", "selected_corpus", "prior_stops"))
    check(first_three == 263, "Table 7 denominator")
    for rate, expected in {"0.15": (0, 0, 0, 3), "0.4": (10, 0.5, 139, 64),
                           "0.65": (19, 1, 1365, 39)}.items():
        diag = archive["overlap"][rate]
        inspections = expand(diag["inspections"])
        conflicts = expand(diag["conflicts"])
        check(len(inspections) == len(conflicts) == 20, "synthetic stratum size")
        check((diag["sat"], median(inspections), max(inspections), median(conflicts)) == expected,
              f"inclusion probability {rate}")
    inspections = expand(archive["selected_inspections"])
    check((len(inspections), inspections.count(1), max(inspections)) == (198, 181, 24),
          "selected-corpus inspections")
    definitive_or_deferred = {"SAFE", "DEFER", "ALERT"}
    for group, expected in (("synthetic", (3360, 3205, 5, 150, 0, 0)),
                            ("corpus", (3163, 2029, 0, 0, 89, 1045)),
                            ("selected_corpus", (198, 82, 0, 0, 10, 106))):
        pairs = archive["event_pairs"][group]
        jointly_finished = [(a, b, n) for a, b, n in pairs
                            if a in definitive_or_deferred and b in definitive_or_deferred]
        check(all(a == b for a, b, _ in jointly_finished), f"{group} verdict disagreements")
        grouped = [sum(n for _, _, n in pairs), sum(n for _, _, n in jointly_finished)]
        for arm in (0, 1):
            for state in ("UNKNOWN", "not_started"):
                grouped.append(sum(row[2] for row in pairs if row[arm] == state))
        check(tuple(grouped) == expected, f"{group} whole-window event coverage")
    print("PASS: 263 + 9 standalone pairs; 155 whole-window pairs; overlap/inspection and coverage checks.")


if __name__ == "__main__":
    main()


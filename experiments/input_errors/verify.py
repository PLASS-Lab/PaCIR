"""Rebuild the three input-error tables from the archived verdicts and controls."""

import argparse
import csv
import gzip
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ERRORS = ("omission", "false_same", "false_different")
DOMAINS = ("switchboard", "callhome", "irc", "tab", "attack")
STATES = dict(S="SAFE", A="ALERT", D="DEFER", I="INCONSISTENT", U="UNKNOWN", N="NOT_EVALUATED")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_gzip(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def definitive_error(verdict, risky):
    return (verdict == "SAFE" and risky) or (verdict == "ALERT" and not risky)


def followup(sequence, labels, exposure):
    first_error = None
    for position in range(exposure, len(sequence) + 1):
        verdict = STATES[sequence[position - 1]]
        if verdict == "INCONSISTENT":
            if position == exposure:
                return "inconsistent_at_exposure"
            return "error_then_inconsistent" if first_error else "inconsistent_later"
        if verdict in ("UNKNOWN", "NOT_EVALUATED"):
            return "censored_without_observed_inconsistency"
        if first_error is None and definitive_error(verdict, labels[position]):
            first_error = position
    return "complete_no_inconsistency"


def paired_key(error, risky, clean, withheld, changed):
    return error, risky, clean, withheld, changed


def build(repo):
    inputs = read_gzip(repo / "data" / "inputs.json.gz")
    runs = read_gzip(HERE / "public_runs.json.gz")
    require(set(runs) == set(inputs) and len(inputs) == 2234, "public window set")
    pairs = Counter()
    follow = Counter()
    states = Counter()
    public_jobs = 0
    disjoint = 0
    for key, record in runs.items():
        window = inputs[key]
        domain = window["domain"]
        require(domain in DOMAINS and domain != "callhome", "unexpected public domain")
        labels = window["reference_risk"]["1"]
        arms = record["verdicts"]
        sites = record["edits"]
        required = {"clean", *sites}
        required.update(e + "_withheld" for e in sites if e != "omission")
        require(required == arms.keys(), "unpaired arm")
        public_jobs += len(arms)
        for sequence in arms.values():
            require(len(sequence) == len(window["supports"]) == len(labels) - 1, "event count")
            states.update(STATES[code] for code in sequence)
        for error, (t, target) in sites.items():
            require(error in ERRORS and 1 <= t <= len(arms["clean"]), "unknown edit")
            withheld = None
            if error == "omission":
                require(target in window["supports"][t - 1] and len(window["supports"][t - 1]) >= 2,
                        "invalid omission")
            else:
                eligible = [p for p in window["packets"] if p["created"] == t and t % 2 == 0
                            and p["left"] == t and p["right"] == target]
                require(len(eligible) == 1, "invalid relation site")
                kind = "different" if error == "false_same" else "same"
                require(eligible[0]["kind"] == kind, "wrong original relation")
                withheld = STATES[arms[error + "_withheld"][t - 1]]
            changed = STATES[arms[error][t - 1]]
            pair = paired_key(error, labels[t], STATES[arms["clean"][t - 1]], withheld, changed)
            pairs[(domain, *pair)] += 1
            follow[(error, followup(arms[error], labels, t))] += 1
            if error == "false_same" and set(window["supports"][t-1]).isdisjoint(window["supports"][target-1]):
                require(changed == "INCONSISTENT", "disjoint false-same case")
                disjoint += 1

    with (HERE / "callhome_aggregates.json").open(encoding="utf-8") as stream:
        restricted = json.load(stream)
    for row in restricted["paired"]:
        pair = paired_key(row["error"], row["reference_risky"], row["clean"], row["withheld"], row["changed"])
        pairs[("callhome", *pair)] += row["count"]
    for row in restricted["followup"]:
        follow[(row["error"], row["category"])] += row["count"]
    states.update(restricted["planned_event_states"])
    disjoint += restricted["false_same_disjoint"]
    return pairs, follow, states, public_jobs, disjoint


def exposure_row(pairs, domain, error, condition="changed"):
    counts = Counter()
    for (d, group, risky, clean, withheld, changed), n in pairs.items():
        if group != error or (domain != "all" and domain != d):
            continue
        verdict = {"changed": changed, "clean": clean, "withheld": withheld}[condition]
        require(verdict in STATES.values(), "unknown verdict")
        counts["windows"] += n
        counts["risky" if risky else "nonrisky"] += n
        counts[verdict] += n
        if definitive_error(verdict, risky):
            counts["FS" if risky else "FA"] += n
    return counts


def main(repo):
    pairs, follow, states, jobs, disjoint = build(repo)
    with (HERE / "table_targets.csv").open(encoding="utf-8") as stream:
        targets = list(csv.DictReader(stream))
    require(len(targets) == 26, "expected 3, 8 and 15 data rows")
    for target in targets:
        counts = exposure_row(pairs, target["domain"], target["error"], target["arm"])
        for field, expected in target.items():
            if field not in ("table", "domain", "error", "arm") and expected != "":
                require(counts[field] == int(expected), f"{target['table']} {target['domain']} {target['error']} {target['arm']} {field}: {counts[field]} != {expected}")
    print("Table 6 (3 rows), S20 (8 rows), S21 (15 rows): all reported numerators, denominators and verdicts agree.")
    for error in ERRORS:
        row = exposure_row(pairs, "all", error)
        print(f"  {error}: FS {row['FS']}/{row['risky']}, FA {row['FA']}/{row['nonrisky']}, "
              f"DEFER {row['DEFER']}, INCONSISTENT {row['INCONSISTENT']}, UNKNOWN {row['UNKNOWN']}")
    corrected = Counter()
    for (_, error, risky, clean, withheld, changed), n in pairs.items():
        if error != "omission" and definitive_error(changed, risky):
            require(withheld == "DEFER", "control for incorrect definitive verdict")
            corrected[error, changed, clean] += n
    require(corrected == {("false_same", "ALERT", "SAFE"): 93, ("false_same", "ALERT", "DEFER"): 37,
                          ("false_same", "SAFE", "DEFER"): 3, ("false_different", "SAFE", "ALERT"): 34,
                          ("false_different", "SAFE", "DEFER"): 6}, "corrected relations")
    require(disjoint == 449, "disjoint supports")
    for error, immediate, later, preceding_error in [
            ("omission", 396, 220, 43), ("false_same", 539, 592, 210), ("false_different", 25, 12, 0)]:
        before = follow[error, "error_then_inconsistent"]
        require((follow[error, "inconsistent_at_exposure"], follow[error, "inconsistent_later"] + before, before)
                == (immediate, later, preceding_error), "follow-up " + error)
        print(f"  {error}: {immediate} immediate and {later} later inconsistencies, "
              f"including {before} preceded by an incorrect definitive verdict.")
    cohorts = {e: exposure_row(pairs, "all", e)["windows"] for e in ERRORS}
    total_jobs = 2 * sum(cohorts.values())
    require((jobs, total_jobs, sum(states.values()), states["UNKNOWN"], states["NOT_EVALUATED"])
            == (12202, 12480, 247384, 1, 5), "planned tasks/events")
    require(sum(corrected.values()) == 173 and follow["false_different", "censored_without_observed_inconsistency"] == 1,
            "paired control or censoring")
    print("173 incorrect relation reversals became DEFER when withheld; 449 disjoint false-same pairs.")
    print(f"{total_jobs} runs and {sum(states.values())} planned event records; 1 UNKNOWN, 5 subsequent events unevaluated.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=HERE.parents[1], help="PaCIR checkout")
    main(parser.parse_args().repo)

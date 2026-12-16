"""Reconstruct Table S19a and the identifier-omission follow-up in S8."""

import argparse
import gzip
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "code"))
from irc_metrics import fixed_partition

STATES = dict(A="ALERT", D="DEFER", S="SAFE", I="INCONSISTENT")
WIDTHS = (40, 50, 60, 70, 100)
DECIDED = {"SAFE", "ALERT"}


def check(flag, label):
    if not flag:
        raise ValueError(label)


def compressed(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def canonical(labels):
    ids = {}
    return [ids.setdefault(k, len(ids)) if k is not None else None for k in labels]


def precheck(extra):
    """Training windows include partial windows and windows without a cue."""
    train = extra["training"]
    check(len(train) == 153 and sum(map(len, train)) == 59821, "training cohort")
    result = {}
    for width in (40, 60, 100):
        windows = []
        for file in train:
            for i in range(0, len(file), width):
                counts = Counter(x for x in file[i:i + width] if x)
                windows.append((sum(counts.values()), len(counts), max(counts.values(), default=0)))
        result[width] = [sum(m >= 2 for _, _, m in windows), len(windows)]
        if width == 60:
            check([median(col) for col in list(zip(*windows))[:2]] == [12, 5], "training medians")
    check(result == {40: [1363, 1579], 60: [1002, 1081], 100: [626, 650]}, "training repeats")
    later = extra["later_histogram"]
    check(all(0 <= n < s and k > 0 for s, n, k in later), "invalid later-mention histogram")
    counts = [sum(k for _, n, k in later if n), sum(k for s, n, k in later if n and s - n == 1)]
    check(counts == [429, 32], "index diagnostics")
    return result, counts


def windows(irc, extra):
    """Map published 60-message supports to anonymous IDs shared within each file."""
    archive = {task["window"]: task["records"] for task in irc["risks"]
               if task["method"] == "pacir" and task["k"] == 1}
    cues = {}
    for file in irc["files"]:
        name = file["id"]
        messages = file["messages"]
        users = [row["message"] for row in messages if row["is_user"]]
        rank = {i: j for j, i in enumerate(users)}
        source = {}
        for window in irc["windows"]:
            if window["file"] != name:
                continue
            local = extra["alignment"][window["id"]]
            check(len(set(local)) == len(local) == window["candidate_count"] - 11, "candidate map")
            ids = window["messages"]
            for col in ("reference", "predicted"):
                check(canonical(window[col]) == canonical([messages[i][col] for i in ids]), col)
            for i, support, rec in zip(ids, window["supports"], archive[window["id"]], strict=True):
                check(i not in source and messages[i]["message"] == i, "cue ordering")
                source[i] = (i, rank[i], [local[j] for j in support],
                             messages[i]["reference"], messages[i]["predicted"], rec["verdict"])
        cues[name] = [source[i] for i in sorted(source)]
    histogram = Counter()
    for size, _, count in extra["later_histogram"]:
        histogram[size] += count
    check(sum(histogram.values()) == 903 and
          histogram == Counter(len(x[2]) for file in cues.values() for x in file), "cue coverage")

    groups = defaultdict(list)
    for name, file in cues.items():
        for width in WIDTHS:
            for cue in file:
                groups[name, width, cue[1] // width].append(cue)
    for (name, width, block), seq in list(groups.items()):
        left = groups.get((name, width, block - 1))
        if width == 60 and left:
            groups[name, "join", block] = left + seq
    check(len(groups) == 480, "IRC tasks")
    return groups


def solve(item):
    """Optional fresh SAT check. No model calls or raw IRC files are needed."""
    from engine_exact_hall import evaluate_prefix
    from monitor import Fragment, Problem

    key, seq = item
    ids = sorted({v for row in seq for v in row[2]})
    # The original IRC protocol included 11 unused candidates in every window.
    values = [str(i).zfill(5) for i in range(len(ids) + 11)]
    mapping = dict(zip(ids, values[:len(ids)], strict=True))
    domain = frozenset(values)
    supports = [frozenset(mapping[z] for z in row[2]) for row in seq]
    result = []
    for t in range(1, len(seq) + 1):
        slots = tuple(f"e{i}" for i in range(min(t, len(domain))))
        fragments = tuple(Fragment(s, frozenset(slots)) for s in supports[:t])
        problem = Problem(domain, slots, dict.fromkeys(slots, domain), fragments, 1, (), ())
        result.append(evaluate_prefix(problem, t).verdict)
    return key, result


def fixed(supports, labels):
    if None in labels:
        return "NOT_EVALUATED"
    sizes, _ = fixed_partition(supports, labels)
    if sizes is None:
        return "INVALID_PARTITION"
    return "ALERT" if min(sizes) == 1 else "SAFE"


def evaluate(groups, traces, workers):
    check(len(traces) == len(groups), "trace count")
    pacir = {}
    for name, width, i in groups:
        pacir[name, width, i] = [STATES[x] for x in traces[f"{name}-{width}-{i}"]]
    if workers:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for key, fresh in pool.map(solve, groups.items()):
                check(fresh == pacir[key], f"SAT replay mismatch {key}")
    verdicts = {}
    for key, seq in groups.items():
        supports, gold, predicted = [], [], []
        scores = []
        for row, verdict in zip(seq, pacir[key], strict=True):
            supports.append(row[2])
            gold.append(row[3])
            predicted.append(row[4])
            ref = fixed(supports, gold)
            check(ref in DECIDED and verdict in (ref, "DEFER"), "reference compatibility")
            if key[1] == 60:
                check(row[5] == verdict, "original 60-message PaCIR run")
            scores.append((ref, fixed(supports, predicted), verdict))
        verdicts[key] = scores
    return verdicts


def lengths(groups, verdicts):
    paired = {w: {} for w in WIDTHS}
    for key, seq in groups.items():
        name, w, _ = key
        if w == "join":
            continue
        for row, scores in zip(seq, verdicts[key], strict=True):
            paired[w][name, row[0]] = scores
    original = paired[60]
    check(len(original) == 903, "test cue count")
    table = {}
    for w, cells in paired.items():
        check(cells.keys() == original.keys(), "unpaired cues")
        valid = [(ref, dla) for ref, dla, _ in cells.values() if dla in DECIDED]
        table[w] = [
            sum(k[1] == w for k in groups),
            sum(ref == "ALERT" for ref, _, _ in cells.values()),
            sum(x[0] != original[k][0] for k, x in cells.items()),
            sum(p in DECIDED for _, _, p in cells.values()),
            sum(x[2] != original[k][2] for k, x in cells.items()),
            sum(ref != dla for ref, dla in valid), len(valid),
        ]
    check(table == {
        40: [118, 472, 218, 580, 277, 44, 476],
        50: [95, 519, 201, 586, 269, 45, 479],
        60: [81, 574, 0, 583, 0, 58, 484],
        70: [67, 619, 199, 575, 265, 50, 450],
        100: [48, 705, 211, 625, 255, 31, 412],
    }, "S19a panel A")
    return table


def boundaries(groups, verdicts):
    signals = {
        "Reference risk": (0, {"ALERT"}),
        "DLA ALERT": (1, {"ALERT"}),
        "Possible risk": (2, {"ALERT", "DEFER"}),
        "PaCIR ALERT": (2, {"ALERT"}),
    }
    table = {signal: [0] * 6 for signal in signals}
    persistence = Counter()
    changed = set()
    examples = {}
    compared = 0
    for key, joined in verdicts.items():
        name, width, block = key
        if width != "join":
            continue
        left = verdicts[name, 60, block - 1]
        reset = verdicts[name, 60, block]
        kept = joined[len(left):]
        rows = groups[name, 60, block]
        check(left == joined[:len(left)] and len(reset) == len(kept), "boundary alignment")
        compared += len(reset)
        for row, before, after in zip(rows, kept, reset, strict=True):
            if before[2] == "ALERT":
                persistence[after[2]] += 1
                if after[2] != "ALERT":
                    check(any(x[2] == "ALERT" for x in left), "lost a new ALERT")
                    changed.add(key)
        for signal, (col, target) in signals.items():
            valid = DECIDED if col != 2 else DECIDED | {"DEFER"}
            if any(x[col] not in valid for x in joined + reset):
                continue
            count = table[signal]
            count[0] += 1
            if any(x[col] in target for x in left):
                continue
            count[1] += 1
            first = next((i for i, x in enumerate(kept) if x[col] in target), None)
            now = next((i for i, x in enumerate(reset) if x[col] in target), None)
            if first is None:
                check(now is None, "unexpected onset after reset only")
                continue
            count[2] += 1
            check(now is None or now >= first, "earlier onset after reset")
            count[5 if now is None else 3 if first == now else 4] += 1
            if signal == "PaCIR ALERT":
                check(len(rows[first][2]) == 1, "non-singleton at a new PaCIR alert")
            if signal in ("Reference risk", "DLA ALERT"):
                cue = (name, rows[first][0])
                if cue in {("f07", 66), ("f02", 302)}:
                    examples[signal, cue] = None if now is None else (
                        rows[now][0], rows[now][1] - rows[first][1])
                    check((kept[first][2], reset[first][2]) == ("DEFER", "SAFE"), "case verdicts")
    check(table == {
        "Reference risk": [71, 11, 9, 5, 3, 1],
        "DLA ALERT": [21, 7, 6, 2, 3, 1],
        "Possible risk": [71, 2, 2, 0, 1, 1],
        "PaCIR ALERT": [71, 29, 15, 15, 0, 0],
    }, "S19a panel B")
    for signal in ("Reference risk", "DLA ALERT"):
        check(examples[signal, ("f07", 66)] == (96, 28), "example of delay")
        check(examples[signal, ("f02", 302)] is None, "example of absence")
    check((compared, len(changed)) == (784, 36), "persistence coverage")
    check(persistence == {"ALERT": 343, "DEFER": 163, "SAFE": 120}, "prior ALERT persistence")
    return table, persistence


def classify(domains):
    """Exact feasibility and K=1 risk, stopping after two supported IDs per block."""
    order = sorted(range(len(domains)), key=lambda i: len(domains[i]))

    def feasible(fixed=None, reserved=None):
        matched = {}

        def augment(block, seen):
            for value in domains[block]:
                if value == reserved or value in seen:
                    continue
                seen.add(value)
                if value not in matched or augment(matched[value], seen):
                    matched[value] = block
                    return True
            return False

        return all(augment(i, set()) for i in order if i != fixed)

    if not feasible():
        return "infeasible"
    for block in order:
        count = 0
        for value in domains[block]:
            if feasible(block, value):
                count += 1
                if count == 2:
                    break
        if count == 1:
            return "risky"
    return "nonrisk"


def domains(supports, owners):
    blocks = {}
    for support, owner in zip(supports, owners, strict=True):
        blocks[owner] = blocks.get(owner, support) & support
    return list(blocks.values())


def alternatives(supports, packets):
    """Enumerate restricted-growth strings satisfying partial-immediate relations."""
    t = len(supports)
    edges = [(p["left"] - 1, p["right"] - 1, p["kind"] == "same")
             for p in packets if p["created"] <= t and p["created"] % 2 == 0]

    def extend(labels):
        if len(labels) == t:
            if all((labels[i] == labels[j]) == same for i, j, same in edges):
                yield classify(domains(supports, labels))
            return
        for value in range(max(labels, default=-1) + 2):
            yield from extend(labels + (value,))

    return Counter(extend(()))


def omission():
    inputs = compressed(ROOT / "data" / "inputs.json.gz")
    runs = compressed(HERE.parent / "input_errors" / "public_runs.json.gz")
    check(inputs.keys() == runs.keys() and len(inputs) == 2234, "omission cohort")
    summary = Counter()
    cases = 0
    for name, run in runs.items():
        window = inputs[name]
        t, removed = run["edits"]["omission"]
        supports = [set(s) for s in window["supports"][:t]]
        labels = window["reference_partition"][:t]
        y = int(window["reference_risk"]["1"][t])
        verdict = STATES[run["verdicts"]["omission"][t - 1]]
        before = domains(supports, labels)
        check(classify(before) == ("risky" if y else "nonrisk"), "original risk")
        supports[-1].remove(removed)
        after = domains(supports, labels)
        check(sum(len(x - z) for x, z in zip(before, after)) <= 1, "extra edges deleted")
        status = classify(after)
        summary[y, status, verdict] += 1
        if not y and verdict == "ALERT":
            check(status == "risky" and min(map(len, after)) == 1, "false ALERT mechanism")
        if y and verdict == "SAFE":
            check(all(supports) and not all(after) and status == "infeasible", "false SAFE mechanism")
            counts = alternatives(supports, window["packets"])
            check(counts["nonrisk"] > 0 and counts["risky"] == 0, "admissible alternatives")
            cases += 1
    check(cases == 13, "all false SAFE cases must be public")
    # Restricted windows contribute counts only. Check their margins against
    # the independently released summaries of the original perturbation runs.
    recorded = json.loads((HERE / "callhome_counts.json").read_text(encoding="utf-8"))
    old = json.loads((HERE.parent / "input_errors" / "callhome_aggregates.json").read_text(encoding="utf-8"))
    marginal = Counter()
    for row in old["paired"]:
        if row["error"] == "omission":
            marginal[int(row["reference_risky"]), row["changed"]] += row["count"]
    aggregates = Counter()
    for y, status, verdict, count in recorded:
        aggregates[y, verdict] += count
        summary[y, status, verdict] += count
    check(sum(aggregates.values()) == 64 and aggregates == marginal, "restricted counts")
    check(summary == {
        (0, "nonrisk", "SAFE"): 723, (0, "nonrisk", "DEFER"): 285,
        (0, "risky", "ALERT"): 50, (0, "risky", "DEFER"): 45,
        (1, "risky", "ALERT"): 224, (1, "risky", "DEFER"): 70,
        (1, "infeasible", "ALERT"): 402, (1, "infeasible", "DEFER"): 90,
        (1, "infeasible", "INCONSISTENT"): 396, (1, "infeasible", "SAFE"): 13,
    }, "S8 reference partition after omission")
    return [[*key, value] for key, value in sorted(summary.items())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sat-workers", type=int, default=0,
                        help="positive number to rerun all 480 PaCIR tasks using that many processes")
    parser.add_argument("--output", type=Path, help="optional destination for the reconstructed tables")
    args = parser.parse_args()
    check(args.sat_workers >= 0, "invalid worker count")
    extra = compressed(HERE / "irc.json.gz")
    training, later = precheck(extra)
    groups = windows(compressed(ROOT / "data" / "irc.json.gz"), extra)
    verdicts = evaluate(groups, extra["traces"], args.sat_workers)
    panel_a = lengths(groups, verdicts)
    panel_b, persistence = boundaries(groups, verdicts)
    changes = omission()
    if args.output:
        report = dict(training=training, later_mentions=later, S19a_A=panel_a,
                      S19a_B=panel_b, persistence=persistence, S8=changes)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("PASS S7.7: 903 IRC cues, 5 lengths, 71 paired boundaries, both S19a panels.")
    if args.sat_workers:
        print("PASS SAT replay: 480 K=1 tasks agree with the archived verdicts.")
    print("PASS S8: 2234 public omissions + 64 recorded contributions, 13 enumerated false SAFE cases.")


if __name__ == "__main__":
    main()

"""Synthetic constructions and an independent exact enumerator (Table 2 and Supplement S6.4)."""
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations


@dataclass
class Case:
    universe: tuple
    sets: list
    k: int
    same: tuple = ()
    different: tuple = ()


def constructions():
    for k in (1, 3, 5):
        n = k + 1
        common = tuple(range(n))
        for h in (k, n):
            for q in (k, n):
                universe = tuple(range(n + q))
                case = Case(universe, [common] * h + [universe], k)
                expected = "DEFER" if (h, q) == (n, k) else "SAFE"
                yield ("bound", k, h, q), case, expected

        a, c, b, d = (tuple(range(i*n, (i+1)*n)) for i in range(4))
        all_ids = a + c + b + d
        xy = (2*n + 1, 2*n + 2)
        anchor_pairs = tuple(pair for pair in combinations(range(1, xy[1]+1), 2) if pair != xy)
        for r in range(n+1):
            supports = [a+c] * (2*n) + [a+b, a[:n-r]+c[:r]+b[:r]+d[:n-r]]
            for relation in ("open", "same", "different"):
                same = (xy,) if relation == "same" else ()
                different = anchor_pairs + ((xy,) if relation == "different" else ())
                case = Case(all_ids, supports, k, same, different)
                expected = "SAFE"
                if relation == "same" and r == 0:
                    expected = "INCONSISTENT"
                elif 1 <= r <= k and relation != "different":
                    expected = "DEFER" if relation == "open" else "ALERT"
                yield ("separation", k, r, relation), case, expected
                if k == 1 and r in (1, 2) and relation == "open":
                    extra = replace(case, sets=supports + [all_ids], same=((1, len(supports)+1),))
                    yield ("extra", k, r, relation), extra, expected


def partitions(case):
    """Generate restricted-growth strings; relation indices in Case are one-based."""
    labels = []

    def visit():
        i = len(labels) + 1
        if i > len(case.sets):
            yield tuple(labels)
            return
        for label in range(max(labels, default=-1)+2):
            if any(labels[a-1] != label for a, b in case.same if b == i):
                continue
            if any(labels[a-1] == label for a, b in case.different if b == i):
                continue
            labels.append(label)
            yield from visit()
            labels.pop()

    yield from visit()


def assignments(domains):
    """Count injective assignments; record values extending to a complete assignment."""
    @lru_cache(maxsize=None)
    def count(i, used):
        if i == len(domains):
            return 1
        return sum(count(i+1, used | bit) for bit in domains[i] if not used & bit)

    total = count(0, 0)
    reached = {0}
    sizes = []
    for i, domain in enumerate(domains):
        next_states = set()
        supported = set()
        for used in reached:
            for bit in domain:
                if not used & bit and count(i+1, used | bit):
                    next_states.add(used | bit)
                    supported.add(bit)
        sizes.append(len(supported))
        reached = next_states
    count.cache_clear()
    return total, sizes


def enumerate_case(case):
    rows = {}
    for labels in partitions(case):
        domains = [set(case.universe) for _ in range(max(labels)+1)]
        for label, candidates in zip(labels, case.sets):
            domains[label].intersection_update(candidates)
        total, supported = assignments([[1 << item for item in domain] for domain in domains])
        if total:
            rows[labels] = (total, tuple(map(len, domains)), tuple(supported))
    return rows


def verdict(rows, k, column):
    risky = {min(row[column]) <= k for row in rows.values()}
    return {frozenset(): "INCONSISTENT", frozenset([True]): "ALERT",
            frozenset([False]): "SAFE", frozenset([True, False]): "DEFER"}[frozenset(risky)]


def verify(evaluate):
    verdicts = Counter()
    changes = Counter()
    pilot = 0
    illustrations = []
    reference_totals = {}
    for key, case, expected in constructions():
        family, k, variable, condition = key
        rows = enumerate_case(case)
        exact = verdict(rows, k, 2)
        raw = verdict(rows, k, 1)
        base, shortcut = evaluate(case)
        assert exact == expected == base == shortcut, (key, exact, expected, base, shortcut)
        if family != "extra":
            verdicts[base] += 1
            changes[raw, exact] += 1
            if family == "bound":
                pilot += k == 1 or (variable == k+1 and condition == k)
                if exact == "DEFER":
                    assert {len(sizes) for _, _, sizes in rows.values() if min(sizes)<=k} == {k+2}
            else:
                pilot += k == 1 or (condition == "open" and variable in (k, k+1))
        if family in ("separation", "extra") and condition == "open" and variable:
            signature = (tuple((p, raw_sizes) for p, (_, raw_sizes, _) in rows.items()),
                         sum(total for total, _, _ in rows.values()))
            assert reference_totals.setdefault((family, k), signature) == signature
            if k == 1:
                merged, separate = [next(row for p, row in rows.items()
                                          if (p[4] == p[5]) == same) for same in (True,False)]
                values = (merged[0], separate[0], merged[1][4], merged[2][4],
                          separate[1][4:], separate[2][4:], exact)
                assert values == ((24,72,2,1,(4,4),(2,2),"DEFER") if variable == 1
                                  else (48,48,2,2,(4,4),(2,2),"SAFE"))
                if family == "extra":
                    assert len(set().union(*case.sets)) == 8
                    illustrations.append([variable, merged[0], separate[0], exact])
    assert verdicts == {"SAFE":33, "DEFER":12, "ALERT":9, "INCONSISTENT":3}
    assert pilot == 19 and changes["SAFE","DEFER"] == 12 and changes["SAFE","ALERT"] == 9
    assert len(illustrations) == 2
    return {"controlled_inputs":sum(verdicts.values()), "pilot":pilot, "subsequent":57-pilot,
            "verdicts":dict(verdicts), "additional_eight_identifier_checks":illustrations}

"""Exact assignment-weighted partition risks for prefixes of at most eight cues."""

from fractions import Fraction
from functools import lru_cache
from math import log1p, prod

GRID = (0.001, 0.01, 0.1, 1.0, 10.0)
KS = (1, 3, 5)


@lru_cache(None)
def parts(n):
    """Represent each block by a cue bit mask, ordered by first occurrence."""
    if n == 0:
        return ((),)
    bit = 1 << (n - 1)
    result = []
    for partition in parts(n - 1):
        result.append(partition + (bit,))
        for i, block in enumerate(partition):
            result.append(partition[:i] + (block | bit,) + partition[i + 1:])
    return tuple(sorted(result, key=len))


@lru_cache(None)
def plan(n):
    """A partition and indices of its strict coarsenings, coarsest first."""
    partitions = parts(n)
    index = {p: i for i, p in enumerate(partitions)}

    def merge(p):
        for q in parts(len(p)):
            if len(q) < len(p):
                merged = tuple(sum(b for i, b in enumerate(p) if m >> i & 1) for m in q)
                yield index[merged]

    return [(p, tuple(merge(p))) for p in partitions]


def subsets(bits, combine):
    """Bit sets for nonempty subsets indexed by subset mask. Index zero is unused."""
    values = [0]
    for x in bits:
        values.extend([x] + [combine(y, x) for y in values[1:]])
    return values


def support_sizes(domains):
    """Given feasibility, remove candidates reserved by tight Hall sets."""
    if len(domains) == 1:
        return (domains[0].bit_count(),)
    supported = list(domains)
    unions = subsets(domains, int.__or__)
    for subset, union in enumerate(unions[1:-1], start=1):
        if subset.bit_count() == union.bit_count():
            for i in range(len(domains)):
                if not (subset >> i & 1):
                    supported[i] &= ~union
    return tuple(x.bit_count() for x in supported)


def partitions(supports):
    """Yield each feasible partition, injective count and supported block sizes."""
    if not 1 <= len(supports) <= 8:
        raise ValueError("expected one to eight cues")
    code = {}
    bits = [sum(1 << code.setdefault(x, len(code)) for x in set(row)) for row in supports]
    if not all(bits):
        raise ValueError("empty candidate set")
    common = subsets(bits, int.__and__)
    counts = []
    for p, coarser in plan(len(bits)):
        domains = tuple(common[i] for i in p)
        # Every assignment induces one equality pattern among these blocks.
        count = prod(x.bit_count() for x in domains)
        if count:
            count -= sum(counts[j] for j in coarser)
        assert count >= 0
        counts.append(count)
        if count:
            sizes = support_sizes(domains)
            assert min(sizes) > 0
            yield p, count, sizes
    assert sum(counts) == prod(x.bit_count() for x in bits)


@lru_cache(None)
def weight(p, eta):
    """Rising factorials multiplied by a common denominator to keep integer weights."""
    e = Fraction(str(eta))
    if e <= 0:
        raise ValueError("eta must be positive")
    return prod(e.numerator + j * e.denominator for b in p for j in range(b.bit_count()))


def evaluate(supports, etas, ref=None):
    """Return (risk vector, last-cue pair probabilities, reference loss) per eta."""
    n = len(supports)
    rows = []
    for p, count, sizes in partitions(supports):
        newest = next(block for block in p if block >> (n - 1))
        rows.append((p, count, min(sizes), newest))
    result = []
    for eta in etas:
        mass = [count * weight(p, eta) for p, count, _, _ in rows]
        total = sum(mass)
        risk = [sum(w for w, row in zip(mass, rows) if row[2] <= k) / total for k in KS]
        pairs = [sum(w for w, row in zip(mass, rows) if row[3] >> i & 1) / total
                 for i in range(n - 1)]
        loss = None
        if ref is not None:
            m = sum(w for w, row in zip(mass, rows) if row[0] == ref)
            if not m:
                raise ValueError("the reference partition is infeasible")
            loss = log1p((total - m) / m)
        result.append((risk, pairs, loss))
    return result


def exact_curve(supports, eta):
    return evaluate(supports, [eta])[0][0]

"""FS+PF inference on ordered candidate sets, with no access to the labels."""

import bisect
import math
import random
from functools import lru_cache
from itertools import accumulate


def support(a):
    m = 0
    for x in a:
        assert x >= 0
        m |= 1 << x
    assert m
    return m


# Enumerate feasible next labels without re-solving all child matches.
# For a matching, arcs go from a matched value to all values in its row.
# Remove rows that can reach a free value. Their matched values can also
# be freed. The remaining values are essential; edges inside this tight
# core need a return path to their row's matched value.
def project(d):
    """Return supported masks, forced-value union and minimum size, or None."""
    n = len(d)
    if not n:
        return (), 0, 999999
    taken = 0
    owner = {}
    m = []
    for i, a in enumerate(d):
        free = a & ~taken
        if free:
            v = free & -free
            m.append(v)
            owner[v] = i
            taken |= v
            continue
        # augment by breadth-first alternating path
        path = {}
        q = [i]
        success = 0
        for j in q:
            w = d[j] & ~taken
            if w:
                v = w & -w
                taken |= v
                while j != i:
                    old = m[j]
                    owner[v] = j
                    m[j] = v
                    j = path[j]
                    v = old
                owner[v] = i
                m.append(v)
                success = 1
                break
            w = d[j]
            while w:
                v = w & -w
                w ^= v
                other = owner[v]
                if other not in path:
                    path[other] = j
                    q.append(other)
        if not success:
            return None
    frozen = taken
    idx = list(range(n))
    while True:
        residual = []
        for i in idx:
            if d[i] & ~frozen:
                frozen ^= m[i]
            else:
                residual.append(i)
        if len(residual) == len(idx):
            break
        idx = residual
    if not frozen:
        return d, 0, min(map(int.bit_count, d))
    out = [a & ~frozen for a in d]
    if all(d[i] == m[i] for i in idx):
        for i in idx:
            out[i] = m[i]
    else:
        # transitive closure on the essential values
        reach = [d[i] for i in idx]
        for j, i in enumerate(idx):
            bit = m[i]
            mask = reach[j]
            for k in range(len(reach)):
                if reach[k] & bit:
                    reach[k] |= mask
        for i in idx:
            bit = m[i]
            allowed = 0
            for j, h in enumerate(idx):
                if reach[j] & bit:
                    allowed |= m[h]
            out[i] = d[i] & allowed
    assert all(out)
    return tuple(out), frozen, min(map(int.bit_count, out))


def binid(x, y):
    k = (x & y).bit_count()
    if k == 0:
        return None
    u = (x | y).bit_count()
    return 4 * bisect.bisect_left((1, 3, 10), k) + bisect.bisect_left(
        (0.1, 0.25, 0.5), k / u
    )


def draws(weights, n, rng):
    cum = list(accumulate(weights))
    h = cum[-1] / n
    u = rng.random()
    return [min(len(cum) - 1, bisect.bisect_right(cum, (i + u) * h)) for i in range(n)]


def child(s, a, j):
    z, d = s
    return (
        z + bytes([j]),
        d + (a,) if j == len(d) else d[:j] + (d[j] & a,) + d[j + 1 :],
    )


def options(s, a, evidence, pr):
    z, d = s
    sup, frozen, _ = pr
    scores = [0.0] * (len(d) + 1)
    for i, v in zip(z, evidence):
        scores[i] += v
    choices = [j for j, b in enumerate(sup) if b & a]
    if a & ~frozen:
        choices.append(len(d))
    return choices, [scores[j] for j in choices]


def risks(supports, theta, tau, stream, n=1024, exact_end=6):
    """Return raw probabilities for K=1,3,5 at each prefix.

    A state is a restricted growth string of block indices and a tuple
    of candidate-set intersections represented by integer bit masks.
    The first six cues are enumerated exactly. Each particle then draws
    one child and absorbs the total extension mass of its parent.
    """
    if n <= 0 or tau <= 0 or exact_end < 1:
        raise ValueError("Invalid filter parameters")
    results = []

    S = [support(a) for a in supports]
    rng = random.Random(stream)
    layers = [(b"", ())]
    log = [0.0]
    weights = [1.0]
    sampled = False
    proj = lru_cache(maxsize=10000)(project)
    for it, a in enumerate(S):
        t = it + 1
        g = [theta[j] / tau if (j := binid(a, b)) is not None else 0.0 for b in S[:it]]
        if t <= exact_end:
            nxt = []
            values = []
            for s, v in zip(layers, log):
                js, incr = options(s, a, g, proj(s[1]))
                for j, ds in zip(js, incr):
                    nxt.append(child(s, a, j))
                    values.append(v + ds)
            if not values:
                raise ArithmeticError("No admissible partition")
            layers = nxt
            log = values
            mx = max(log)
            raw = [math.exp(x - mx) for x in log]
        else:
            if not sampled:
                ids = draws(weights, n, rng)
                layers = [layers[i] for i in ids]
                sampled = True
                weights = [1.0 / n] * n
            nxt = []
            raw = []
            cache = {}
            for s, v in zip(layers, weights):
                key = s[0]
                pack = cache.get(key)
                if pack is None:
                    js, inc = options(s, a, g, proj(s[1]))
                    if not js:
                        cache[key] = False
                        continue
                    cum = tuple(accumulate(math.exp(x) for x in inc))
                    pack = (js, cum, {})
                    cache[key] = pack
                if not pack:
                    continue
                js, cum, kids = pack
                ix = min(len(js) - 1, bisect.bisect_right(cum, rng.random() * cum[-1]))
                j = js[ix]
                if j not in kids:
                    kids[j] = child(s, a, j)
                nxt.append(kids[j])
                raw.append(v * cum[-1])
            layers = nxt
            if not layers or not sum(raw):
                raise ArithmeticError("Particle extinction")
        ztot = math.fsum(raw)
        weights = [w / ztot for w in raw]
        mins = [proj(s[1])[2] for s in layers]
        risk = [
            min(1.0, math.fsum(w for w, m in zip(weights, mins) if m <= k))
            for k in (1, 3, 5)
        ]
        ess = 1.0 / math.fsum(w * w for w in weights)
        results.append(risk)
        if sampled and ess < n / 2:
            ids = draws(weights, n, rng)
            layers = [layers[i] for i in ids]
            weights = [1.0 / n] * n
    return results

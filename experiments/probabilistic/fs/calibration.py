"""Monotone calibration and policy cutoffs for Section S9.

Call fit and choose on separate development roles. No held-out observations
enter either optimization.
"""

from collections import Counter, defaultdict
import math

TARGETS = (0.005, 0.01, 0.02, 0.05)


def sigmoid(z):
    e = math.exp(-abs(z))
    return 1 / (1 + e) if z >= 0 else e / (1 + e)


def logit(p):
    p = max(1e-6, min(1 - 1e-6, p))
    return math.log(p / (1 - p))


def fit(rows):
    """Fit (a,b) to (raw risk, reference label) pairs by damped Newton steps."""
    data = Counter((logit(p), y) for p, y in rows if p is not None)
    if len({y for x, y in data}) != 2:
        raise ValueError("Both reference labels are required")

    def loss(a, b):
        return ((a - 1) ** 2 + b * b) * 0.5 + math.fsum(
            w * (max(z, 0) - y * z + math.log1p(math.exp(-abs(z))))
            for (x, y), w in data.items()
            for z in (a * x + b,)
        )

    def derivatives(a, b):
        ga = a - 1
        gb = b
        aa = bb = 1.0
        ab = 0.0
        for (x, y), w in data.items():
            q = sigmoid(a * x + b)
            e = w * (q - y)
            v = w * q * (1 - q)
            ga += x * e
            gb += e
            aa += x * x * v
            ab += x * v
            bb += v
        return ga, gb, aa, ab, bb

    # First minimize over b on the boundary a=0. If the right derivative
    # there is nonnegative, the convex objective attains its minimum there.
    a = b = 0.0
    for _ in range(40):
        _, g, _, _, v = derivatives(a, b)
        b -= g / v
        if abs(g) < 1e-8:
            break
    if derivatives(a, b)[0] >= 0:
        return [a, b]
    for _ in range(90):
        ga, gb, aa, ab, bb = derivatives(a, b)
        if max(abs(ga), abs(gb)) < 1e-7:
            break
        det = aa * bb - ab * ab
        da = (bb * ga - ab * gb) / det
        db = (aa * gb - ab * ga) / det
        e = loss(a, b)
        step = 1.0
        while (
            a - step * da < 0 or loss(a - step * da, b - step * db) > e + 1e-12
        ) and step > 1e-14:
            step *= 0.5
        a -= step * da
        b -= step * db
    if a < 0 or max(map(abs, derivatives(a, b)[:2])) >= 0.0001:
        raise ArithmeticError("Calibration failed to converge")
    return [a, b]


def adjust(x, ab):
    return sigmoid(ab[0] * logit(x) + ab[1]) if x is not None else None


def verdict(x, policy):
    if x is None:
        return "UNKNOWN"
    return "SAFE" if x <= policy["a"] else ("ALERT" if x >= policy["b"] else "ABSTAIN")


def choose(rows, r):
    """Maximize decisions under separate empirical false SAFE and false ALERT caps."""
    counts = defaultdict(lambda: [0, 0])
    pos = sum(y for p, y in rows)
    neg = len(rows) - pos
    if min(pos, neg) <= 0:
        raise ValueError("Both reference labels are required")
    for p, y in rows:
        if p is not None:
            counts[p][y] += 1
    scores = sorted(counts)
    prefix = [(0, 0)]
    for p in scores:
        prefix.append(tuple(i + j for i, j in zip(prefix[-1], counts[p])))
    # At each fixed lower cutoff we need only the smallest eligible upper
    # cutoff: increasing it would strictly reduce the number of decisions.
    first = next(j for j, cm in enumerate(prefix) if prefix[-1][0] - cm[0] <= r * neg)
    best = None
    for i, (tn, fn) in enumerate(prefix):
        if fn > r * pos:
            break
        j = max(first, i)
        fp = prefix[-1][0] - prefix[j][0]
        d = tn + fn + fp + prefix[-1][1] - prefix[j][1]
        a = scores[i - 1] if i else -1.0
        b = scores[j] if j < len(scores) else 2.0
        score = (-d, fn, fp, a, -b)
        if best is None or score < best:
            best = score
            out = dict(
                a=a,
                b=b,
                decisions=d,
                false_safe=fn,
                false_alarm=fp,
                risky=pos,
                nonrisk=neg,
            )
    return out


def fit_logistic(counts):
    """Profile out b by bisection; solve the monotone profile gradient for a >= 0.

    The sum of log losses plus ((a-1)^2+b^2)/2 is strictly convex. Disjoint
    pairs have structural probability zero, independent of a,b, so do not enter.
    """
    points = [(x, y, n) for (x, y), n in sorted(counts.items()) if n]
    if not points:
        raise ValueError("No comparable calibration pairs")

    def gradient(a):
        radius = 40 + a * max(abs(x) for x, _, _ in points)
        lo, hi = -radius, radius
        for _ in range(60):
            b = (lo + hi) / 2
            db = b + math.fsum(n * (sigmoid(a * x + b) - y) for x, y, n in points)
            if db > 0:
                hi = b
            else:
                lo = b
        b = (lo + hi) / 2
        da = a - 1 + math.fsum(n * x * (sigmoid(a * x + b) - y) for x, y, n in points)
        return da, b

    zero, intercept = gradient(0.0)
    if zero >= 0:
        return 0.0, intercept
    lo, hi = 0.0, 1.0
    while gradient(hi)[0] < 0:
        hi *= 2
        if not math.isfinite(hi):
            raise ArithmeticError("Slope was not bracketed")
    for _ in range(60):
        a = (lo + hi) / 2
        if gradient(a)[0] > 0:
            hi = a
        else:
            lo = a
    a = (lo + hi) / 2
    da, b = gradient(a)
    if abs(da) > 1e-7 * max(1.0, a):
        raise ArithmeticError("Sigmoid calibration did not converge")
    return a, b

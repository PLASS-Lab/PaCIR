"""Drop-in alternate for engine_exact_hall.evaluate_prefix with that module on sys.path.

Only the Hall-positive branch of the archived PaCIR decision procedure is
specialized. No SAT constraints, matching procedure or engine budgets change.
"""
from time import perf_counter
from engine import Limited, Limits, Result
from engine_exact_hall import ExactHallQuery


def merge_closed(problem, t, scope):
    """Sufficient conditions for coarsening with a shared candidate."""
    if scope != "occupied_targets":
        return False
    if any(max(i, j) <= t for i, j in problem.cannot_links):
        return False
    if any(a != problem.universe for a in problem.anchors.values()):
        return False
    slots = frozenset(problem.slots)
    return all(f.domain == slots for f in problem.fragments[:t])


class ShortcutQuery(ExactHallQuery):
    def verdict(self):
        self.stats["skipped_nonrisk"] = False
        self.build()
        if not self.solve():
            return "INCONSISTENT", False, False
        small = self.small_query(self.problem.k, "local_risk")
        if self.solve(small):
            risk, _ = self.inspect("local_risk")
            if not risk:
                raise AssertionError("feasible local risk must survive support filtering")
            possible = True
        elif len(self.problem.slots) <= self.problem.k + 1:
            possible = False
        else:
            relaxed = self.small_query(len(self.problem.slots) - 1, "potential_refined_risk")
            possible = self.search(relaxed, True, "potential_refined_risk")
            # Earlier calls established feasibility and raw-risk UNSAT.
            # A maximally merged admissible partition has disjoint block
            # domains here, hence is non-risky. Hall SAT supplies the other side.
            if possible and merge_closed(self.problem, self.t, self.scope):
                self.stats["skipped_nonrisk"] = True
                return "DEFER", True, False
        if not possible:
            return "SAFE", False, False
        nonrisk = self.search(self.nonrisk_query(), False, "nonrisk")
        return ("DEFER", True, False) if nonrisk else ("ALERT", True, True)


def evaluate_prefix(problem, t, *, scope="occupied_targets", limits=None, compress=True, symmetry=True):
    if type(t) is not int or not 0 <= t <= len(problem.fragments):
        raise ValueError("invalid prefix")
    if scope not in {"occupied_targets", "known_targets"}:
        raise ValueError("invalid scope")
    if type(compress) is not bool or type(symmetry) is not bool:
        raise ValueError("optimization switches must be boolean")
    started = perf_counter()
    query = ShortcutQuery(problem, t, scope, limits or Limits(), compress, symmetry)
    try:
        try:
            verdict, possible, certain = query.verdict()
            reason = None
        except Limited as exc:
            verdict, possible, certain, reason = "UNKNOWN", None, None, str(exc)
        return Result(t, verdict, possible, certain, reason,
                      {**query.metrics(), "seconds": perf_counter() - started})
    finally:
        query.close()

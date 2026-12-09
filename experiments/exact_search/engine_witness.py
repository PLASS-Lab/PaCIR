"""Exact non-risk queries using the public PaCIR prefix engine."""

from collections import defaultdict
from math import inf
from pathlib import Path
import sys
from time import perf_counter
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
if not (REPO / "code" / "engine_exact_hall.py").is_file():
    raise RuntimeError("Install this directory under experiments/exact_search in the PaCIR release.")
sys.path.insert(0, str(REPO / "code"))
from engine import Limited, Limits
from engine_exact_hall import ExactHallQuery


class NonRiskQuery(ExactHallQuery):
    """Keep the historical full verdict path; replace only its final query."""

    def __init__(self, problem, t, scope, limits, compress, symmetry,
                 method, external_only, verify_model):
        if external_only:
            # The archive checks these with integer comparisons. No finite
            # counter can trigger them. solve() below bypasses its conflict cap.
            limits = SimpleNamespace(variables=inf, clauses=inf, refinements=inf)
        super().__init__(problem, t, scope, limits, compress, symmetry)
        self.method = method
        self.external_only = external_only
        self.verify_model = verify_model
        self.witness_variables = {}
        self.w_count = 0
        self.verified = False
        self.nonrisk = None
        self.nonrisk_meter = None
        self.nonrisk_seconds = 0.0

    def solve(self, *assumptions):
        if self.external_only:
            self.calls += 1
            return self.solver.solve(assumptions=list(assumptions))
        return super().solve(*assumptions)

    def nonrisk_query(self):
        self.nonrisk_started = perf_counter()
        self.nonrisk_meter = self.counters()
        if self.method == "iterative":
            return super().nonrisk_query()
        selector = self.var(("query", "witness_nonrisk"))
        for focus in self.problem.slots:
            focus_ids = defaultdict(list)
            for j in range(self.problem.k + 1):
                same_id = defaultdict(list)
                for slot in self.problem.slots:
                    choices = []
                    for asset, candidate in self.z[slot].items():
                        lit = self.pool.id()
                        self.w_count += 1
                        if self.verify_model:
                            self.witness_variables[focus, j, slot, asset] = lit
                        choices.append(lit)
                        same_id[asset].append(lit)
                        if slot == focus:
                            focus_ids[asset].append(lit)
                        for condition in (self.occ[focus], self.occ[slot], candidate):
                            self.add([-selector, -lit, condition])
                    self.add([-selector, -self.occ[focus], -self.occ[slot], *choices])
                    self.cardinality(choices, 1, "atmost", [-selector])
                for copies in same_id.values():
                    self.cardinality(copies, 1, "atmost", [-selector])
            for copies in focus_ids.values():
                self.cardinality(copies, 1, "atmost", [-selector])
        return selector

    def search(self, selector, wanted, label):
        if label != "nonrisk":
            return super().search(selector, wanted, label)
        if self.method == "iterative":
            self.nonrisk = super().search(selector, False, label)
        else:
            self.nonrisk = self.solve(selector)
            if self.nonrisk and self.verify_model:
                self.check_witness()
                self.verified = True
        return self.nonrisk

    def check_witness(self):
        """Decode X/O/W, then verify using original fragments and identifiers."""
        model = {v for v in self.solver.get_model() if v > 0}
        p = self.problem
        fragments = p.fragments[:self.t]
        labels = []
        for i, fragment in enumerate(fragments):
            options = [slot for slot in fragment.domain if self.x[i, slot] in model]
            if len(options) != 1:
                raise AssertionError("Invalid recovered partition")
            labels.append(options[0])
        active = {slot for slot, lit in self.occ.items() if lit in model}
        if active != (set(p.slots) if self.scope == "known_targets" else set(labels)):
            raise AssertionError("Partition and active slots disagree")
        for same, links in [(True, p.must_links), (False, p.cannot_links)]:
            for i, j in links:
                if max(i, j) <= self.t and (labels[i-1] == labels[j-1]) != same:
                    raise AssertionError("Partition violates an approved link")
        domains = {slot: set(p.anchors[slot]) for slot in active}
        for slot, fragment in zip(labels, fragments):
            domains[slot].intersection_update(fragment.support)
        assignments = defaultdict(dict)
        for (focus, j, slot, asset), lit in self.witness_variables.items():
            if lit not in model:
                continue
            if focus not in active or slot not in active or asset not in domains[slot]:
                raise AssertionError("Witness edge incompatible with original input")
            matching = assignments[focus, j]
            if slot in matching or asset in matching.values():
                raise AssertionError("Witness does not assign distinct identifiers")
            matching[slot] = asset
        for focus in active:
            distinct = set()
            for j in range(p.k + 1):
                matching = assignments[focus, j]
                if matching.keys() != active:
                    raise AssertionError("Witness does not cover all active slots")
                distinct.add(matching[focus])
            if len(distinct) != p.k + 1:
                raise AssertionError("Insufficient distinct supported IDs for focus")

    def counters(self):
        return dict(self.solver.accum_stats(), calls=self.calls, inspections=self.refinements)

    def query_metrics(self):
        counters = self.counters()
        prior = self.nonrisk_meter if self.nonrisk_meter is not None else counters
        metrics = self.metrics()
        metrics.update(nonrisk_entered=self.nonrisk_meter is not None,
                       nonrisk_seconds=self.nonrisk_seconds, witness_variables=self.w_count,
                       witness_model_verified=self.verified)
        for key in ("calls", "inspections", "conflicts", "decisions", "propagations"):
            metrics["nonrisk_" + key] = counters[key] - prior[key]
        return metrics


def evaluate(problem, t, method, *, standalone=False, external_only=False, verify_model=False,
             scope="occupied_targets", compress=True, symmetry=True, limits=None):
    if method not in {"iterative", "witness"} or scope not in {"known_targets", "occupied_targets"}:
        raise ValueError("Unsupported method or target scope")
    if type(t) is not int or not 0 <= t <= len(problem.fragments):
        raise ValueError("Invalid prefix")
    if external_only and limits is not None:
        raise ValueError("Internal caps supplied for external-only evaluation")
    start = perf_counter()
    query = NonRiskQuery(problem, t, scope, limits or Limits(), compress, symmetry,
                       method, external_only, verify_model)
    try:
        reason = possible = certain = None
        try:
            if standalone:
                query.build()
                result = query.search(query.nonrisk_query(), False, "nonrisk")
                verdict = "SAT" if result else "UNSAT"
            else:
                verdict, possible, certain = query.verdict()
                if verdict == "INCONSISTENT":
                    possible = certain = None
        except Limited as exc:
            verdict, reason = "UNKNOWN", str(exc)
        if query.nonrisk_meter is not None:
            query.nonrisk_seconds = perf_counter() - query.nonrisk_started
        metrics = query.query_metrics()
    finally:
        query.close()
    metrics["seconds"] = perf_counter() - start
    return dict(verdict=verdict, possible=possible, certain=certain, reason=reason,
                nonrisk=query.nonrisk, metrics=metrics)

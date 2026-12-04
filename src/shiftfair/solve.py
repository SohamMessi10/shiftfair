"""Finding a schedule with CP-SAT.

The model has one Boolean per (person, shift) the person can do, true when they are assigned.
Availability is therefore enforced by construction: there is no variable to set for a shift
someone can't do. The other hard rules are linear constraints:

- staffing: the people on a shift add up to exactly `needed`;
- hour limit: the minutes a person works add up to at most their limit;
- no overlap: at any moment, a person is on at most one shift. Shifts are intervals, so it is
  enough to say this at each shift's start time: if two shifts overlap, one of them starts while
  the other is in progress. That gives one "at most one" constraint per start time and person,
  instead of one per pair of overlapping shifts.

Every schedule found is re-checked by `check.py`, which doesn't use any of this.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from functools import reduce
from math import ceil, gcd
from time import monotonic

from ortools.sat.python import cp_model

from shiftfair.check import Score, check, score
from shiftfair.model import Assignment, Problem, Willingness


class Status(StrEnum):
    OPTIMAL = "optimal"          # a schedule, proven best under the objective
    FEASIBLE = "feasible"        # a schedule without a complete optimality proof
    INFEASIBLE = "infeasible"    # proven: no schedule satisfies the hard rules
    UNKNOWN = "unknown"          # the time limit came before either a schedule or a proof


class SolverBug(RuntimeError):
    """The solver returned a schedule the independent checker rejects: a bug in the model."""


@dataclass(frozen=True)
class Result:
    status: Status
    assignment: Assignment | None
    score: Score | None
    wall_time: float             # seconds the solver ran
    conflicts: int
    branches: int

    stage: str | None = None
    bound: int | None = None

    @property
    def found(self) -> bool:
        return self.assignment is not None


@dataclass
class Model:
    """A CP-SAT model of the problem's hard rules, and its assignment variables."""
    problem: Problem
    cp: cp_model.CpModel
    x: dict[tuple[str, str], cp_model.IntVar]       # (person, shift id) -> assigned

    def minutes(self, name: str):
        """The minutes a person works, as a linear expression."""
        return sum(self.problem.shift(s).duration * var for (p, s), var in self.x.items() if p == name)


def build(problem: Problem) -> Model:
    cp = cp_model.CpModel()
    x = {(person.name, shift_id): cp.new_bool_var(f"{person.name}@{shift_id}")
         for person in problem.people for shift_id in person.availability}
    model = Model(problem, cp, x)
    for shift in problem.shifts:
        available = problem.available_for(shift.id)
        cp.add(sum(x[p.name, shift.id] for p in available) == shift.needed
               if shift.needed <= len(available) else False)
    for person in problem.people:
        mine = [problem.shift(s) for s in person.availability]
        if person.max_minutes < sum(s.duration for s in mine):
            cp.add(model.minutes(person.name) <= person.max_minutes)
        for start in sorted({s.begins for s in mine}):
            in_progress = [x[person.name, s.id] for s in mine if s.begins <= start < s.ends]
            if len(in_progress) > 1:
                cp.add_at_most_one(in_progress)
    return model


STATUSES = {cp_model.OPTIMAL: Status.OPTIMAL, cp_model.FEASIBLE: Status.FEASIBLE,
            cp_model.INFEASIBLE: Status.INFEASIBLE, cp_model.UNKNOWN: Status.UNKNOWN}


def solve(problem: Problem, *, time_limit: float = 10.0, workers: int = 8, seed: int = 0,
          fairness_slack: int = 0) -> Result:
    """Optimize fairness, then preference counts within slack in squared minutes."""
    if fairness_slack < 0:
        raise ValueError("fairness slack must be nonnegative")
    start = monotonic()
    if any(s.needed > len(problem.available_for(s.id)) for s in problem.shifts):
        return Result(Status.INFEASIBLE, None, None, monotonic() - start, 0, 0)
    model = build(problem)
    cp = model.cp
    # A smaller unit makes the square domains tighter when shifts share a duration factor.
    unit = reduce(gcd, (s.duration for s in problem.shifts), 0) or 1
    scale = unit ** 2
    squares = []
    bounds = []
    for person in problem.people:
        bound = min(person.max_minutes, sum(problem.shift(s).duration for s in person.availability))
        bound //= unit
        minutes = cp.new_int_var(0, bound, "work units")
        cp.add(unit * minutes == model.minutes(person.name))
        square = cp.new_int_var(0, bound ** 2, "squared work units")
        bounds.append(bound ** 2)
        cp.add_multiplication_equality(square, [minutes, minutes])
        squares.append(square)
    fairness = sum(squares)
    if problem.people:
        count = len(problem.people)
        share, extra = divmod(problem.needed_minutes // unit, count)
        cp.add(fairness >= (count - extra) * share ** 2 + extra * (share + 1) ** 2)
    preferred = sum(model.x[p.name, s] for p in problem.people for s, w in p.availability.items()
                    if w == Willingness.PREFER)
    avoided = sum(model.x[p.name, s] for p in problem.people for s, w in p.availability.items()
                  if w == Willingness.AVOID)

    assignment = None
    conflicts = branches = 0

    def optimize(expression):
        nonlocal assignment, conflicts, branches
        cp.minimize(expression)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(0, time_limit - (monotonic() - start))
        solver.parameters.num_workers = workers
        solver.parameters.random_seed = seed
        code = solver.solve(cp)
        if code not in STATUSES:
            raise SolverBug(f"CP-SAT returned {solver.status_name(code)}: {cp.validate()}")
        conflicts += solver.num_conflicts
        branches += solver.num_branches
        if code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            chosen: dict[str, set[str]] = {s.id: set() for s in problem.shifts}
            cp.clear_hints()
            for (name, shift_id), var in model.x.items():
                assigned = solver.boolean_value(var)
                cp.add_hint(var, int(assigned))
                if assigned:
                    chosen[shift_id].add(name)
            assignment = {s: frozenset(names) for s, names in chosen.items()}
            if violations := check(problem, assignment):
                raise SolverBug("the solver's schedule breaks rules: " + "; ".join(map(str, violations)))
        return STATUSES[code], solver

    def result(status, stage=None, bound=None):
        return Result(status, assignment, score(problem, assignment) if assignment is not None else None,
                      monotonic() - start, conflicts, branches, stage, bound)

    status, solver = optimize(fairness)
    if status == Status.FEASIBLE:
        return result(status, "squared minutes", max(0, ceil(solver.best_objective_bound)) * scale)
    if status != Status.OPTIMAL:
        return result(status)
    ceiling = min(sum(bounds), solver.value(fairness) + fairness_slack // scale)
    cp.add(fairness <= ceiling)

    # Minimize negative preferred assignments, then fix that count before minimizing avoids.
    preference_stages = ((-preferred, "negative preferred assignments", lambda s: -s.prefer),
                         (avoided, "avoided assignments", lambda s: s.avoid))
    for objective, stage, value in preference_stages:
        if isinstance(objective, int):
            continue
        cp.add(objective <= value(score(problem, assignment)))
        status, solver = optimize(objective)
        if status == Status.INFEASIBLE:
            raise SolverBug("an optimization stage rejected the preceding valid schedule")
        if status != Status.OPTIMAL:
            return result(Status.FEASIBLE, stage, ceil(solver.best_objective_bound) if status == Status.FEASIBLE else None)
        cp.add(objective == solver.value(objective))
    return result(Status.OPTIMAL)

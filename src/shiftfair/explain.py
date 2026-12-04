"""Explain infeasibility with direct checks or an irreducible set of requirements."""

from dataclasses import dataclass
from time import monotonic

from ortools.sat.python import cp_model

from shiftfair.model import Problem, format_minutes
from shiftfair.solve import SolverBug, Status


@dataclass(frozen=True)
class Explanation:
    status: Status
    reasons: tuple[str, ...] = ()
    minimal: bool = False


def quick_reason(problem: Problem) -> str | None:
    for shift in problem.shifts:
        available = problem.available_for(shift.id)
        if len(available) < shift.needed:
            names = ", ".join(p.name for p in available)
            suffix = f" ({names})" if names else ""
            return f"{shift.label()} needs {shift.needed} people, but only {len(available)} available{suffix}."
    capacity = sum(p.max_minutes for p in problem.people)
    if capacity < problem.needed_minutes:
        return (f"The shifts need {format_minutes(problem.needed_minutes)} in total, "
                f"but volunteers can work at most {format_minutes(capacity)}.")
    return None


def conflict_model(problem: Problem):
    cp = cp_model.CpModel()
    reasons = {}
    x = {(p.name, s.id): cp.new_bool_var("") for p in problem.people for s in problem.shifts}

    def rule(constraint, reason):
        enabled = cp.new_bool_var("")
        constraint.only_enforce_if(enabled)
        reasons[enabled.index] = reason

    for s in problem.shifts:
        rule(cp.add(sum(x[p.name, s.id] for p in problem.people) == s.needed),
             f"{s.label()} needs {s.needed} people.")
    for p in problem.people:
        if p.max_minutes < sum(s.duration for s in problem.shifts):
            rule(cp.add(sum(s.duration * x[p.name, s.id] for s in problem.shifts) <= p.max_minutes),
                 f"{p.name} can work at most {format_minutes(p.max_minutes)}.")
        unavailable = [s.label() for s in problem.shifts if not p.can_do(s.id)]
        if unavailable:
            rule(cp.add(sum(x[p.name, s.id] for s in problem.shifts if not p.can_do(s.id)) == 0),
                 f"{p.name} is unavailable for {', '.join(unavailable)}.")
    for i, first in enumerate(problem.shifts):
        for second in problem.shifts[i + 1:]:
            if first.overlaps(second):
                for p in problem.people:
                    rule(cp.add(x[p.name, first.id] + x[p.name, second.id] <= 1),
                         f"{p.name} cannot work both {first.label()} and {second.label()} because they overlap.")
    return cp, reasons


def explain(problem: Problem, *, time_limit: float = 10.0) -> Explanation:
    if reason := quick_reason(problem):
        return Explanation(Status.INFEASIBLE, (reason,))
    deadline = monotonic() + time_limit
    cp, reasons = conflict_model(problem)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1

    def test(indices):
        cp.clear_assumptions()
        cp.add_assumptions([cp.get_bool_var_from_proto_index(index) for index in indices])
        solver.parameters.max_time_in_seconds = max(0, deadline - monotonic())
        status = solver.solve(cp)
        if status == cp_model.MODEL_INVALID:
            raise SolverBug(cp.validate())
        return status

    status = test(reasons)
    if status != cp_model.INFEASIBLE:
        return Explanation(Status.UNKNOWN if status == cp_model.UNKNOWN else Status.FEASIBLE)
    core = list(solver.sufficient_assumptions_for_infeasibility())
    minimal = True
    for index in core.copy():
        subset = [candidate for candidate in core if candidate != index]
        status = test(subset)
        if status == cp_model.UNKNOWN:
            minimal = False
            break
        if status == cp_model.INFEASIBLE:
            core = subset
    return Explanation(Status.INFEASIBLE, tuple(reasons[index] for index in core), minimal)

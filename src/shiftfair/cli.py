"""The `shiftfair` command.

Exit codes: 0 done (inputs valid, a valid schedule given or found); 1 the schedule breaks a rule,
or no schedule was found; 2 the inputs can't be used (a missing file, a malformed value) or the
command line is wrong; 3 an internal error: the solver's schedule failed the independent check.
"""

from __future__ import annotations

import argparse
import sys
from math import isfinite
from pathlib import Path

from shiftfair import __version__

EXIT_OK, EXIT_INVALID, EXIT_USAGE, EXIT_BUG = 0, 1, 2, 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shiftfair",
        description="Schedule volunteers to shifts: every hard rule holds, hours are spread as evenly as possible, "
                    "and an impossible schedule comes with the reason.")
    parser.add_argument("--version", action="version", version=f"shiftfair {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    check = commands.add_parser("check", help="check the input files, and a schedule if given",
                                description="Check that the shifts and availability files can be used and, given a "
                                            "schedule (rows of shift,person), that it breaks no rule.")
    check.add_argument("shifts", type=Path, help="shifts CSV: shift,date,start,end,needed")
    check.add_argument("availability", type=Path, help="availability CSV: person,max_hours and a column per shift")
    check.add_argument("schedule", type=Path, nargs="?", help="a schedule CSV with shift and person columns")

    solve = commands.add_parser("solve", help="find a schedule that breaks no rule",
                                description="Find a schedule that meets every hard rule: availability, exact "
                                            "staffing, hour limits, no overlapping shifts.")
    solve.add_argument("shifts", type=Path, help="shifts CSV: shift,date,start,end,needed")
    solve.add_argument("availability", type=Path, help="availability CSV: person,max_hours and a column per shift")
    solve.add_argument("--out", type=Path, metavar="CSV", help="also write the schedule here")
    solve.add_argument("--time-limit", type=float, default=10.0, metavar="SECONDS",
                       help="stop searching after this long (default 10)")
    solve.add_argument("--workers", type=int, default=8, metavar="N", help="solver threads (default 8)")
    solve.add_argument("--html", type=Path, metavar="FILE", help="write a static HTML report")
    solve.add_argument("--ics-dir", type=Path, metavar="DIR", help="write one calendar per volunteer")
    solve.add_argument("--fairness-slack", type=int, default=0, help="allowed increase in squared minutes")

    explain = commands.add_parser("explain", help="diagnose impossible staffing requirements")
    tradeoff = commands.add_parser("tradeoff", help="compare preference outcomes at several fairness budgets")
    for command in (explain, tradeoff):
        command.add_argument("shifts", type=Path)
        command.add_argument("availability", type=Path)
        command.add_argument("--time-limit", type=float, default=10.0, metavar="SECONDS")
    tradeoff.add_argument("--slack", type=int, nargs="+", default=[0, 3600, 14400, 57600],
                          help="budgets in squared minutes (each solve has its own time limit)")
    demo = commands.add_parser("demo", help="generate and run a synthetic club schedule")
    demo.add_argument("directory", type=Path)
    demo.add_argument("--impossible", action="store_true", help="demonstrate an infeasible schedule")
    return parser


def check_command(args) -> int:
    from shiftfair.check import check, minutes_worked, score
    from shiftfair.load import InputError, load_problem, load_schedule
    from shiftfair.model import format_minutes

    try:
        problem = load_problem(args.shifts, args.availability)
        assignment = load_schedule(args.schedule, problem) if args.schedule is not None else None
    except InputError as exc:
        _print_issues(exc)
        return EXIT_USAGE
    days = len({s.date for s in problem.shifts})
    capacity = sum(p.max_minutes for p in problem.people)
    print(f"{args.shifts.name}: {len(problem.shifts)} shifts over {days} day{'s' * (days != 1)}, "
          f"needing {format_minutes(problem.needed_minutes)} of work in total")
    print(f"{args.availability.name}: {len(problem.people)} people, willing to work up to "
          f"{format_minutes(capacity)} in total")
    if assignment is None:
        return EXIT_OK
    violations = check(problem, assignment)
    if violations:
        print(f"{args.schedule.name}: breaks {len(violations)} rule{'s' * (len(violations) != 1)}:")
        for violation in violations:
            print(f"  {violation}")
        return EXIT_INVALID
    result = score(problem, assignment)
    worked = minutes_worked(problem, assignment)
    print(f"{args.schedule.name}: valid. Hours from {format_minutes(min(worked.values()))} to "
          f"{format_minutes(max(worked.values()))}; {result.prefer} preferred and {result.avoid} avoided "
          f"assignment{'s' * (result.avoid != 1)}")
    return EXIT_OK


def _load(args):
    """The problem, or None after printing why it can't be used."""
    from shiftfair.load import InputError, load_problem
    try:
        return load_problem(args.shifts, args.availability)
    except InputError as exc:
        _print_issues(exc)
        return None


def _print_issues(exc) -> None:
    print(f"shiftfair: the input can't be used ({len(exc.issues)} problem{'s' * (len(exc.issues) != 1)}):",
          file=sys.stderr)
    for issue in exc.issues:
        print(f"  {issue}", file=sys.stderr)


def solve_command(args) -> int:
    from shiftfair.report import schedule_lines, write_calendars, write_html, write_schedule
    from shiftfair.solve import SolverBug, Status, solve

    if not (isfinite(args.time_limit) and args.time_limit > 0):
        print("shiftfair: --time-limit must be a positive number of seconds", file=sys.stderr)
        return EXIT_USAGE
    if args.workers < 1:
        print("shiftfair: --workers must be 1 or more", file=sys.stderr)
        return EXIT_USAGE
    if args.fairness_slack < 0:
        print("shiftfair: --fairness-slack must be nonnegative", file=sys.stderr)
        return EXIT_USAGE
    problem = _load(args)
    if problem is None:
        return EXIT_USAGE
    try:
        result = solve(problem, time_limit=args.time_limit, workers=args.workers, fairness_slack=args.fairness_slack)
    except SolverBug as exc:
        print(f"shiftfair: internal error, please report it: {exc}", file=sys.stderr)
        return EXIT_BUG
    took = f"{result.wall_time:.2f} s"
    if result.status == Status.INFEASIBLE:
        print(f"infeasible: no schedule can meet every rule (proven in {took})")
        _show_explanation(problem, args.time_limit)
        return EXIT_INVALID
    if result.status == Status.UNKNOWN:
        print(f"unknown: no schedule found within {args.time_limit:g} s, and no proof that none exists; "
              "try a longer --time-limit")
        return EXIT_INVALID
    print(f"{result.status}: a schedule that breaks no rule (found in {took}; checked independently)")
    for line in schedule_lines(problem, result.assignment):
        print(line)
    print(f"score: {result.score.squared_minutes} squared minutes, "
          f"{result.score.prefer} preferred, {result.score.avoid} avoided")
    if result.stage:
        print(f"unfinished objective: {result.stage}; lower bound: "
              f"{result.bound if result.bound is not None else 'unavailable'}")
    for path, write in ((args.out, write_schedule), (args.html, write_html), (args.ics_dir, write_calendars)):
        if path is None:
            continue
        try:
            write(path, problem, result.assignment)
        except (OSError, OverflowError) as exc:
            print(f"shiftfair: can't write {path}: {exc}", file=sys.stderr)
            return EXIT_USAGE
        print(f"wrote {path}")
    return EXIT_OK


def _show_explanation(problem, time_limit):
    from shiftfair.explain import explain
    from shiftfair.solve import Status

    result = explain(problem, time_limit=time_limit)
    if result.reasons:
        if len(result.reasons) > 1:
            print("Minimal conflict:" if result.minimal else "Conflict (minimality not proven):")
        for reason in result.reasons:
            print(f"  {reason}")
    elif result.status == Status.UNKNOWN:
        print("unknown: the explanation time limit expired")
    else:
        print("feasible: every hard rule can be met")
    return EXIT_OK if result.status == Status.FEASIBLE else EXIT_INVALID


def explain_command(args):
    if not (isfinite(args.time_limit) and args.time_limit > 0):
        print("shiftfair: --time-limit must be positive and finite", file=sys.stderr)
        return EXIT_USAGE
    problem = _load(args)
    return EXIT_USAGE if problem is None else _show_explanation(problem, args.time_limit)


def tradeoff_command(args):
    from shiftfair.solve import Status, solve

    if not (isfinite(args.time_limit) and args.time_limit > 0) or min(args.slack) < 0:
        print("shiftfair: use a positive finite time limit and nonnegative budgets", file=sys.stderr)
        return EXIT_USAGE
    problem = _load(args)
    if problem is None:
        return EXIT_USAGE
    print("budget (min²)  score (min²)  std dev (h)  prefer  avoid  status")
    for slack in sorted(set(args.slack)):
        result = solve(problem, time_limit=args.time_limit, fairness_slack=slack)
        if not result.found:
            print(f"{slack:13}  {result.status}")
            return EXIT_INVALID
        count = len(problem.people)
        variance = max(0, result.score.squared_minutes / count - (problem.needed_minutes / count) ** 2)
        print(f"{slack:13}  {result.score.squared_minutes:12}  {variance ** 0.5 / 60:11.2f}  "
              f"{result.score.prefer:6}  {result.score.avoid:5}  {result.status}")
        if result.status == Status.FEASIBLE:
            print(f"  Search ended before proving the {result.stage} objective.")
    return EXIT_OK


def demo_command(args):
    from shiftfair.demo import write_demo

    directory = args.directory
    try:
        args.shifts, args.availability = write_demo(directory, impossible=args.impossible)
    except OSError as exc:
        print(f"shiftfair: can't generate demo: {exc}", file=sys.stderr)
        return EXIT_USAGE
    print(f"Synthetic demo inputs in {directory}")
    args.time_limit, args.workers, args.fairness_slack = 10.0, 8, 0
    args.out, args.html, args.ics_dir = directory / "schedule.csv", directory / "report.html", directory / "calendars"
    return solve_command(args)


COMMANDS = {"check": check_command, "solve": solve_command, "explain": explain_command,
            "tradeoff": tradeoff_command, "demo": demo_command}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

from pathlib import Path

from ortools.sat.python import cp_model

from shiftfair.cli import main
from shiftfair.explain import conflict_model, explain
from shiftfair.solve import Status, solve
from tests.helpers import person, problem, shift


def test_fairness_slack_can_buy_preferred_assignments():
    p = problem([shift("a", "09:00", "10:00"), shift("b", "10:00", "11:00")],
                [person("Ana", a="prefer", b="prefer"), person("Ben", a="yes", b="yes")])
    fair = solve(p)
    assert fair.status == Status.OPTIMAL
    assert fair.score.squared_minutes == 7200 and fair.score.prefer == 1
    assert solve(p, fairness_slack=7199).score == fair.score
    flexible = solve(p, fairness_slack=7200)
    assert flexible.status == Status.OPTIMAL
    assert flexible.score.squared_minutes == 14400 and flexible.score.prefer == 2


def test_overlap_explanation_is_irreducible():
    p = problem([shift("a", "09:00", "11:00"), shift("b", "10:00", "12:00")],
                [person("Ana", a="yes", b="yes")])
    result = explain(p)
    assert result.status == Status.INFEASIBLE and result.minimal
    assert len(result.reasons) == 3 and any("overlap" in reason for reason in result.reasons)
    cp, rules = conflict_model(p)
    core = [cp.get_bool_var_from_proto_index(i) for i, text in rules.items() if text in result.reasons]
    solver = cp_model.CpSolver()
    cp.add_assumptions(core)
    assert solver.solve(cp) == cp_model.INFEASIBLE
    for removed in core:
        cp.clear_assumptions()
        cp.add_assumptions([var for var in core if var.index != removed.index])
        assert solver.solve(cp) == cp_model.OPTIMAL


def test_demo_exports_and_checks(tmp_path: Path, capsys):
    target = tmp_path / "example"
    assert main(["demo", str(target)]) == 0
    inputs = [str(target / "shifts.csv"), str(target / "availability.csv")]
    assert main(["check", *inputs, str(target / "schedule.csv")]) == 0
    assert main(["tradeoff", *inputs, "--slack", "0"]) == 0
    assert "std dev" in capsys.readouterr().out
    assert "Content-Security-Policy" in (target / "report.html").read_text()
    calendars = list((target / "calendars").glob("*.ics"))
    assert len(calendars) == 15
    assert sum(path.read_bytes().count(b"BEGIN:VEVENT\r\n") for path in calendars) == 40


def test_impossible_demo_explains_shortage(tmp_path, capsys):
    assert main(["demo", str(tmp_path), "--impossible"]) == 1
    assert "needs 16 people, but only" in capsys.readouterr().out
    assert not (tmp_path / "schedule.csv").exists()


def test_exports_escape_text_and_preserve_overnight_dates(tmp_path):
    from shiftfair.report import write_calendars, write_html

    name = "<Ana>, " + "é" * 40
    p = problem([shift("night", "22:00", "01:00")], [person(name, night="yes")])
    assignment = {"night": frozenset({name})}
    report = tmp_path / "report.html"
    write_html(report, p, assignment)
    write_calendars(tmp_path, p, assignment)
    assert "&lt;Ana&gt;," in report.read_text()
    data = next(tmp_path.glob("*.ics")).read_bytes()
    assert all(len(line) <= 75 for line in data.split(b"\r\n"))
    assert b"X-WR-CALNAME:<Ana>\\," in data
    assert b"DTSTART:20261205T220000\r\nDTEND:20261206T010000\r\n" in data

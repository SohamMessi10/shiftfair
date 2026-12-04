"""Showing and saving a schedule."""

from __future__ import annotations

import csv
import io
from itertools import groupby
from pathlib import Path

from shiftfair.check import minutes_worked
from shiftfair.model import Assignment, Problem, format_minutes

SCHEDULE_HEADER = ["shift", "date", "start", "end", "person"]


def schedule_lines(problem: Problem, assignment: Assignment) -> list[str]:
    """The schedule by day, then each person's hours."""
    lines = []
    shifts = sorted(problem.shifts, key=lambda s: (s.begins, s.id))
    width = max(len(s.id) for s in shifts)
    for day, todays in groupby(shifts, key=lambda s: s.date):
        lines.append(f"{day:%a %Y-%m-%d}")
        for shift in todays:
            names = ", ".join(sorted(assignment.get(shift.id, ()))) or "(nobody)"
            lines.append(f"  {shift.start:%H:%M}–{shift.end:%H:%M}  {shift.id:<{width}}  {names}")
    worked = minutes_worked(problem, assignment)
    lines.append("hours: " + "  ".join(f"{name} {format_minutes(minutes)}"
                                       for name, minutes in sorted(worked.items(), key=lambda kv: (-kv[1], kv[0]))))
    return lines


def schedule_csv(problem: Problem, assignment: Assignment) -> str:
    """One row per person per shift, in time order. `shiftfair check` reads it back."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    for shift in sorted(problem.shifts, key=lambda s: (s.begins, s.id)):
        for name in sorted(assignment.get(shift.id, ())):
            writer.writerow([shift.id, shift.date.isoformat(), f"{shift.start:%H:%M}", f"{shift.end:%H:%M}", name])
    return out.getvalue()


def write_schedule(path: Path, problem: Problem, assignment: Assignment) -> None:
    Path(path).write_text(schedule_csv(problem, assignment), encoding="utf-8")


def write_html(path: Path, problem: Problem, assignment: Assignment) -> None:
    """Write an escaped, self-contained schedule with a restrictive CSP."""
    from html import escape

    rows = "".join(
        f"<tr><th scope='row'>{escape(s.label())}{' (+1 day)' if s.end < s.start else ''}</th>"
        f"<td>{escape(', '.join(sorted(assignment.get(s.id, ()))))}</td></tr>"
        for s in sorted(problem.shifts, key=lambda s: (s.begins, s.id))
    )
    totals = "".join(f"<tr><th scope='row'>{escape(name)}</th><td>{format_minutes(minutes)}</td></tr>"
                     for name, minutes in sorted(minutes_worked(problem, assignment).items()))
    path.write_text(
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'\">"
        "<title>ShiftFair schedule</title><h1>Volunteer schedule</h1>"
        "<table><caption>Assignments (local time)</caption><thead><tr>"
        "<th scope='col'>Shift</th><th scope='col'>Volunteers</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        "<table><caption>Hours per volunteer</caption><thead><tr>"
        "<th scope='col'>Volunteer</th><th scope='col'>Hours</th></tr></thead>"
        f"<tbody>{totals}</tbody></table></html>\n", encoding="utf-8")


def write_calendars(directory: Path, problem: Problem, assignment: Assignment) -> None:
    """Write one calendar per volunteer with floating local times."""
    import datetime as dt
    import hashlib

    def escape(value):
        return value.replace("\\", "\\\\").replace("\r\n", "\n").replace("\r", "\n").replace(
            "\n", "\\n").replace(",", "\\,").replace(";", "\\;")

    def fold(line):
        part = bytearray()
        for char in line:
            data = char.encode()
            if len(part) + len(data) > 75:
                yield bytes(part)
                part = bytearray(b" ")
            part.extend(data)
        yield bytes(part)

    directory.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    for person in problem.people:
        identity = hashlib.sha256(person.name.encode()).hexdigest()
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ShiftFair//Volunteer Schedule//EN",
                 f"X-WR-CALNAME:{escape(person.name)}"]
        for shift in sorted(problem.shifts, key=lambda s: (s.begins, s.id)):
            if person.name not in assignment.get(shift.id, ()):
                continue
            starts = dt.datetime.combine(shift.date, shift.start)
            ends = starts + dt.timedelta(minutes=shift.duration)
            event = hashlib.sha256(repr((person.name, shift.id, starts)).encode()).hexdigest()
            lines.extend(["BEGIN:VEVENT", f"UID:{event}@shiftfair", f"DTSTAMP:{stamp}",
                          f"DTSTART:{starts:%Y%m%dT%H%M%S}", f"DTEND:{ends:%Y%m%dT%H%M%S}",
                          f"SUMMARY:{escape(shift.id)}", "END:VEVENT"])
        lines.append("END:VCALENDAR")
        (directory / f"volunteer-{identity[:16]}.ics").write_bytes(
            b"\r\n".join(part for line in lines for part in fold(line)) + b"\r\n")

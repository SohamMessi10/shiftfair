"""Run from the repository root after installing ShiftFair."""

import datetime as dt
from collections import Counter
from statistics import median

from shiftfair.model import Person, Problem, Shift, Willingness
from shiftfair.solve import solve


def instance(count: int) -> Problem:
    shifts = tuple(Shift(f"s{i}", dt.date(2026, 12, 7) + dt.timedelta(days=i // 4),
                         dt.time(8 + 2 * (i % 4)), dt.time(10 + 2 * (i % 4)), 2)
                   for i in range(count))
    people = tuple(Person(f"Volunteer {j}", 8 * 60,
                          {s.id: Willingness.YES for i, s in enumerate(shifts) if (i + j) % 5 != 0})
                   for j in range(count))
    return Problem(shifts, people)


def main() -> None:
    print("shifts  people  workers  median_s  outcomes  distinct_optimal_schedules")
    for count in (10, 20, 40):
        problem = instance(count)
        for workers in (1, 8):
            runs = [solve(problem, workers=workers, seed=seed, time_limit=3) for seed in range(5)]
            outcomes = Counter(str(run.status) for run in runs)
            schedules = {tuple(run.assignment.items()) for run in runs if run.status == "optimal"}
            print(f"{count:6}  {count:6}  {workers:7}  {median(r.wall_time for r in runs):8.4f}  "
                  f"{dict(outcomes)}  {len(schedules)}")


if __name__ == "__main__":
    main()

# ShiftFair

ShiftFair builds volunteer schedules from two CSV files. It enforces availability, exact staffing,
hour limits, and no double-booking. It balances hours across volunteers, then optimizes preferences.
When no schedule can satisfy the rules, it explains which requirements conflict.

## Try the demo

Requires Python 3.12 or newer. From a checkout:

```sh
python -m pip install .
shiftfair demo out/demo
shiftfair check out/demo/shifts.csv out/demo/availability.csv out/demo/schedule.csv
shiftfair tradeoff out/demo/shifts.csv out/demo/availability.csv
shiftfair demo out/impossible --impossible
```

The demo uses synthetic data for 15 volunteers and 20 shifts. Open `out/demo/report.html` in a
browser, or import a volunteer's calendar from `out/demo/calendars`. The calendar title identifies
the volunteer. Calendar times use the importing calendar's local time. Each demo invocation needs
a directory without existing demo input files.

## Use your own inputs

`shifts.csv`

```csv
shift,date,start,end,needed
sat-am,2026-12-05,09:00,12:00,1
sat-night,2026-12-05,22:00,01:00,1
```

`availability.csv`

```csv
person,max_hours,sat-am,sat-night
Ana,6,prefer,yes
Ben,4,no,avoid
```

Availability cells accept `prefer`, `yes`, `avoid`, `no`, or blank. All dates and times are
local. An earlier end time crosses midnight. Durations use the wall clock across daylight-saving
transitions. Keep real names and availability files in a private location outside version control.

```sh
shiftfair solve shifts.csv availability.csv --out schedule.csv --html report.html --ics-dir calendars
shiftfair explain shifts.csv availability.csv
shiftfair tradeoff shifts.csv availability.csv --slack 0 28800 57600
```

## Fairness and solver outcomes

ShiftFair first minimizes the sum of squared minutes worked, including volunteers who work zero
minutes. It then maximizes preferred assignments and, among those schedules, minimizes avoided
assignments. Use `--fairness-slack` to allow an increase in the squared-minute score before
optimizing preferences. The trade-off table also shows standard deviation in hours.

| Status | Meaning | Exit code |
| --- | --- | --- |
| `optimal` | The solver proved each objective for the selected fairness budget | 0 |
| `feasible` | The checker verified a schedule, with at least one objective still unproven | 0 |
| `infeasible` | The solver or a direct check proved the requirements conflict | 1 |
| `unknown` | The time limit expired before the solver found a schedule or proved infeasibility | 1 |

Invalid input or output errors exit with 2. An internal solver or checker error exits with 3.
The default search budget is 10 seconds. Automatic conflict diagnosis after an infeasible solve
has its own budget of the same duration. When diagnosis runs out of time after finding a conflict,
it can report the conflict without proof that every listed requirement is necessary.

## Development

```sh
python -m pip install -e '.[dev]'
python -m ruff check src tests benchmarks
python -m pytest
python benchmarks/run.py
```

See the [design](docs/design.md) and [benchmark results](docs/benchmarks.md).

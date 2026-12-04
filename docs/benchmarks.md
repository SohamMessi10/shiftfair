# Benchmarks

Run `python benchmarks/run.py` from an installed checkout. The generator creates two-person
shifts of equal duration and assigns patterned availability. Each row uses five solver seeds and
a three-second search budget per seed. Time includes model construction and independent checks.

| Shifts | Volunteers | Workers | Median seconds | Proven optimal | Distinct optimal schedules |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 10 | 1 | 0.0066 | 5/5 | 5 |
| 10 | 10 | 8 | 0.0060 | 5/5 | 5 |
| 20 | 20 | 1 | 0.0320 | 5/5 | 5 |
| 20 | 20 | 8 | 0.0158 | 5/5 | 5 |
| 40 | 40 | 1 | 0.9415 | 5/5 | 5 |
| 40 | 40 | 8 | 0.0674 | 5/5 | 5 |

Measured on Apple Silicon macOS with CPython 3.12 and OR-Tools 9.15.6755. Different seeds
produced equally optimal schedules in both worker configurations. Workload and timing vary with
shift durations, availability, and overlap patterns.

## Demo trade-off

| Extra squared minutes allowed | Actual squared minutes | Standard deviation (h) | Preferred | Avoided |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 1,584,000 | 0.94 | 37 | 0 |
| 57,600 | 1,641,600 | 1.40 | 38 | 0 |

In the synthetic week, one extra preferred assignment costs about 0.45 hours of additional
standard deviation. Both results were proven optimal for their respective budgets.

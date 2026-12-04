"""Generate reproducible, synthetic input files."""

import csv
from datetime import date, timedelta
from pathlib import Path
from random import Random

NAMES = ("Ada", "Ben", "Cleo", "Dev", "Eli", "Freya", "Gia", "Hugo", "Inez", "Jun",
         "Kai", "Lina", "Milo", "Noor", "Omar")


def write_demo(directory: Path, *, impossible: bool = False) -> tuple[Path, Path]:
    rng = Random(6)
    directory.mkdir(parents=True, exist_ok=True)
    shifts = directory / "shifts.csv"
    availability = directory / "availability.csv"
    for path in (shifts, availability):
        if path.exists():
            raise FileExistsError(f"{path} already exists")
    ids = [f"shift-{i + 1:02}" for i in range(20)]
    with shifts.open("x", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["shift", "date", "start", "end", "needed"])
        for i, name in enumerate(ids):
            day = date(2026, 12, 7) + timedelta(days=i // 3)
            hour = 9 + 3 * (i % 3)
            writer.writerow([name, day, f"{hour:02}:00", f"{hour + 2:02}:00",
                             len(NAMES) + 1 if impossible and i == 0 else 2])
    with availability.open("x", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["person", "max_hours", *ids])
        for index, name in enumerate(NAMES):
            values = [rng.choice(("yes", "prefer", "no", "avoid")) for _ in ids]
            for i in range(len(ids)):
                if index in (2 * i % len(NAMES), (2 * i + 1) % len(NAMES)):
                    values[i] = rng.choice(("yes", "prefer"))
            writer.writerow([name, 8, *values])
    return shifts, availability

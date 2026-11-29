"""Generate sample CSV datasets for Big Data demos and tests.

Usage (from backend/ with venv active):

    python -m app.scripts.generate_bigdata_sample
    python -m app.scripts.generate_bigdata_sample --rows 60000 --out ../docs/sample-datasets/bigdata-large.csv
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DEFAULT_SMALL = REPO / "docs" / "sample-datasets" / "bigdata-small.csv"
DEFAULT_LARGE = REPO / "docs" / "sample-datasets" / "bigdata-large.csv"

HEADERS = [
    "sample_id",
    "collected_at",
    "analyte",
    "value",
    "unit",
    "instrument",
    "operator_note",
]


def write_csv(path: Path, rows: int, seed: int = 42) -> None:
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    analytes = [
        ("glucose_mmol_l", "mmol_l", 5.5, 1.2),
        ("creatinine_umol_l", "umol_l", 80, 15),
        ("sodium_mmol_l", "mmol_l", 140, 3),
        ("potassium_mmol_l", "mmol_l", 4.2, 0.4),
    ]
    notes = [
        "routine run",
        "repeat requested",
        "good specimen",
        "possible hemolysis",
        "normal appearance",
        "invalid barcode",
        "",
        "NA",
    ]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADERS)
        for i in range(rows):
            name, unit, mean, std = analytes[i % len(analytes)]
            value = rng.gauss(mean, std)
            if i % 97 == 0:
                value = ""  # missing
            elif i % 211 == 0:
                value = value * 4  # outlier
            elif i % 307 == 0:
                value = "N/A"
            row_note = notes[i % len(notes)]
            # intentional duplicate every 1000 rows (copy previous pattern)
            sample_id = f"S{(i % 1000) + 10000}" if i % 1000 < 3 and i > 3 else f"S{10000 + i}"
            day = 1 + (i % 28)
            writer.writerow(
                [
                    sample_id,
                    f"2026-03-{day:02d}T{(i % 24):02d}:00:00Z",
                    name,
                    value if value == "" or isinstance(value, str) else round(float(value), 3),
                    unit,
                    ["Cobas-8000", "Architect-ci8200", "AU5800"][i % 3],
                    row_note,
                ]
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=0, help="If set, write a single file with this many rows")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    if args.rows and args.out:
        write_csv(args.out, args.rows)
        print(f"Wrote {args.rows} rows to {args.out}")
        return
    write_csv(DEFAULT_SMALL, 500)
    write_csv(DEFAULT_LARGE, 60_000)
    print(f"Wrote {DEFAULT_SMALL} (500 rows)")
    print(f"Wrote {DEFAULT_LARGE} (60000 rows)")


if __name__ == "__main__":
    main()

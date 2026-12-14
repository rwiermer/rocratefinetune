import csv
from pathlib import Path

def summarize(source, destination):
    with source.open() as stream:
        count = sum(int(row["count"]) for row in csv.DictReader(stream))
    destination.write_text(f"total\n{count}\n")

summarize(Path("data") / "counts.csv", Path("results") / "totals.csv")

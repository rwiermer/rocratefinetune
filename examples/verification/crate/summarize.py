import csv
from collections import defaultdict
from statistics import mean

values = defaultdict(list)
with open("intermediate/clean.csv") as f:
    for row in csv.DictReader(f):
        values[row["station"]].append(int(row["celsius"]))
with open("results/means.csv", "w", newline="") as out:
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["station", "mean [°C]"])
    for station, group in values.items():
        writer.writerow([station, mean(group)])

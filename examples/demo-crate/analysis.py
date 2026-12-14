import csv
from collections import defaultdict
from statistics import mean

values = defaultdict(list)
with open("data/temperatures.csv") as f:
    for row in csv.DictReader(f):
        values[row["station"]].append(int(row["celsius"]))
with open("results/means.csv", "w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["station", "mean"])
    for station, readings in values.items():
        writer.writerow([station, mean(readings)])

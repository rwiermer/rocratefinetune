import csv

with open("data/raw.csv") as f, open("intermediate/clean.csv", "w", newline="") as out:
    writer = csv.writer(out, lineterminator="\n")
    for row in csv.reader(f):
        if row[1]:
            writer.writerow(row)

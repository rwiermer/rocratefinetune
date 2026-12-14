from cratebench.learn import load
from research.paths import DATA


def rows():
    return load(DATA / "dataset")

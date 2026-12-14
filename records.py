from pathlib import Path
from cratebench.learn import load

ROOT = Path(__file__).parent


def rows():
    return load(ROOT / "dataset")

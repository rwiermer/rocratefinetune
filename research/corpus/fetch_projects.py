"""Download missing pinned archives and check the four manifest entries per project."""

import csv
import hashlib
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

from research.corpus.compendia import PROJECTS
from research.paths import DATA


def verify(path, revision, rows):
    with zipfile.ZipFile(path) as archive:
        if archive.comment.decode() != revision:
            raise ValueError(f"Revision mismatch in {path}")
        for row in rows:
            (member,) = [
                x
                for x in archive.infolist()
                if x.filename.partition("/")[2] == row["path"]
            ]
            if (
                member.file_size != int(row["bytes"])
                or hashlib.sha256(archive.read(member)).hexdigest() != row["sha256"]
            ):
                raise ValueError(row["url"])


def fetch(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (DATA / "sources/projects.csv").open() as f:
        inventory = list(csv.DictReader(f))
    for repo in PROJECTS:
        rows = [r for r in inventory if r["project"] == repo]
        (rev,) = {r["revision"] for r in rows}
        dest = folder / (repo.replace("/", "__") + ".zip")
        if not dest.exists():
            temp = dest.with_suffix(".part")
            with (
                urllib.request.urlopen(
                    f"https://codeload.github.com/{repo}/zip/{rev}", timeout=120
                ) as src,
                temp.open("wb") as out,
            ):
                shutil.copyfileobj(src, out)
            verify(temp, rev, rows)
            temp.replace(dest)
        else:
            verify(dest, rev, rows)
        print(repo, len(rows))


if __name__ == "__main__":
    fetch(Path(sys.argv[1] if len(sys.argv) > 1 else "raw9/code"))

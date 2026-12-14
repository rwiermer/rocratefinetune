import concurrent.futures as cf
import json
import urllib.parse as p
import urllib.request as u
import xml.etree.ElementTree as ET
from pathlib import Path


def get(id):
    path = Path(f"full18/{id}.xml")
    try:
        if not path.exists():
            b = u.urlopen(
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{id}/fullTextXML",
                timeout=35,
            ).read(8000000)
            if not b.strip():
                raise ValueError("empty")
            path.write_bytes(b)
        a = ET.fromstring(path.read_bytes())
        title = "".join(a.find(".//article-title").itertext())
        print(
            id,
            a.get("article-type"),
            a.find(".//license").attrib.get("{http://www.w3.org/1999/xlink}href"),
            title[:60],
            flush=True,
        )
    except Exception as e:
        print(id, str(e)[:58], flush=True)


def search(t):
    q = f'TITLE_ABS:"{t}" AND OPEN_ACCESS:Y AND IN_EPMC:Y AND LICENSE:"cc by" AND PUB_YEAR:2023 AND PUB_TYPE:"research-article"'
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + p.urlencode(
        dict(query=q, format="json", pageSize=40)
    )
    try:
        path = Path("full18/" + t + ".json")
        if not path.exists():
            path.write_bytes(u.urlopen(url, timeout=40).read())
        d = json.loads(path.read_bytes())
        print(t, d["hitCount"], flush=True)
        return [r["pmcid"] for r in d["resultList"]["result"][:14] if "pmcid" in r]
    except Exception as e:
        print(t, e, flush=True)
        return []


if __name__ == "__main__":
    Path("full18").mkdir(exist_ok=True)
    with cf.ThreadPoolExecutor(5) as pool, cf.ThreadPoolExecutor(7) as fetch:
        for ids in pool.map(
            search,
            [
                "urban heat",
                "forest cover",
                "rainfall",
                "public transport",
                "student engagement",
                "household income",
                "physical activity",
                "renewable energy",
                "bird diversity",
                "soil moisture",
                "sleep duration",
                "job satisfaction",
            ],
        ):
            for id in ids:
                fetch.submit(get, id)

"""Public DOI lookups. Only explicit DOI values leave the machine."""

import hashlib
import json
import re
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

PATTERN = re.compile(r"(?<![\w.])10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+", re.I)
ENDPOINTS = {
    "datacite": "https://api.datacite.org/dois/",
    "crossref": "https://api.crossref.org/works/",
}


def doi(value):
    s = re.sub(
        r"^(?:doi:\s*|https?://(?:dx\.)?doi.org/)",
        "",
        "" if not isinstance(value, str) else value.strip(),
        flags=re.I,
    ).lower()
    if not PATTERN.fullmatch(s) or len(s) > 250 or ".." in s.split("/"):
        return None
    return s


def find(text):
    for m in PATTERN.finditer(text):
        s = m[0].rstrip(".,;")
        while s.endswith(")") and s.count(")") > s.count("("):
            s = s[:-1]
        if s.endswith((".svg", ".png", "/full")):
            continue
        if "img.shields.io/badge/" in text[: m.start()]:
            continue
        if re.fullmatch(r"10\.1101/\d+v\d+", s) and (
            "biorxiv.org/" in text or "medrxiv.org/" in text
        ):
            s = re.sub(r"v\d+$", "", s)
        if doi(s):
            yield doi(s)


def orcid(v):
    if not isinstance(v, str):
        return None
    s = re.sub("^https?://orcid.org/", "", v.strip(), flags=re.I).upper()
    if not re.fullmatch(r"(?:[0-9]{4}-){3}[0-9]{3}[0-9X]", s):
        return None
    total = 0
    for ch in s.replace("-", "")[:-1]:
        total = (total + int(ch)) * 2
    return (
        "https://orcid.org/" + s
        if s[-1] == "0123456789X"[(12 - total % 11) % 11]
        else None
    )


def person(x):
    if not isinstance(x, dict):
        return None
    given = x.get("given-names") or x.get("givenName") or x.get("given")
    family = x.get("family-names") or x.get("familyName") or x.get("family")
    n = " ".join(
        s.strip() for s in [given, family] if isinstance(s, str) and s.strip()
    ) or x.get("name")
    if not isinstance(n, str) or not n.strip():
        return None
    org = x.get("nameType") == "Organizational" or (
        x.get("name") and not (family or given) and x.get("type") == "organization"
    )
    result = {"@type": "Organization" if org else "Person", "name": n.strip()[:300]}
    oid = orcid(x.get("orcid") or x.get("ORCID"))
    for tag in x.get("nameIdentifiers") or []:
        if (
            isinstance(tag, dict)
            and str(tag.get("nameIdentifierScheme")).upper() == "ORCID"
        ):
            oid = orcid(tag.get("nameIdentifier"))
    if oid and not org:
        result["@id"] = oid
    return result


def normalize(key, provider, raw):
    obj = json.loads(raw)
    if provider == "datacite":
        x = obj["data"]["attributes"]
        title = x["titles"][0]["title"]
        authors = x.get("creators")
        ident = x["doi"]
        kind = x.get("types", {}).get("resourceTypeGeneral")
    else:
        x = obj["message"]
        title = x["title"][0]
        authors = x.get("author")
        ident = x["DOI"]
        kind = x.get("type")
    if doi(ident) != key or not isinstance(title, str) or not title.strip():
        raise ValueError("Unmatched DOI or title")
    return dict(
        doi=key,
        provider=provider,
        title=title.strip()[:500],
        kind=kind,
        authors=[p for a in (authors or [])[:1000] if (p := person(a))],
        sha256=hashlib.sha256(raw).hexdigest(),
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def lookup(key, cache, online=False):
    key = doi(key)
    if not key:
        raise ValueError("Invalid DOI")
    if isinstance(cache, dict):
        item = cache.get(key)
        if item and item["doi"] != key:
            raise ValueError("Mismatched frozen record")
        return item
    providers = (
        ["datacite", "crossref"]
        if key.startswith(("10.5281/", "10.17605/", "10.5061/"))
        else ["crossref", "datacite"]
    )
    for provider in providers:
        fp = cache / (
            hashlib.sha256(key.encode()).hexdigest() + "." + provider + ".json"
        )
        if fp.is_file():
            if fp.stat().st_size > 4000000:
                raise ValueError("Oversized cached response")
            return normalize(key, provider, fp.read_bytes())
    if not online:
        return None
    cache.mkdir(exist_ok=True, parents=True)
    for provider in providers:
        url = ENDPOINTS[provider] + quote(key, safe="/")
        try:
            with build_opener(NoRedirect).open(
                Request(
                    url,
                    headers={
                        "Accept": "application/json",
                        "User-Agent": "crateprep/0.12",
                    },
                ),
                timeout=15,
            ) as f:
                raw = f.read(4000001)
        except HTTPError as e:
            if e.code == 404:
                continue
            raise
        if len(raw) > 4000000:
            raise ValueError("Oversized response")
        info = normalize(key, provider, raw)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as t:
            t.write(raw)
        Path(t.name).replace(
            cache
            / (hashlib.sha256(key.encode()).hexdigest() + "." + provider + ".json")
        )
        return info
    return None

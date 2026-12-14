"""Aggregate coverage separately from checks against published fixture labels."""

from collections import Counter

from research.evaluation.score import output, read
from research.paths import RESULTS, ROOT

W = RESULTS / "whole"


def contextual(rows):
    authors = {r["id"]: r["author"] for r in read(ROOT / "cratebench/holdout.json")}
    orcids = read(ROOT / "cratebench/orcids.json")
    registry = read(W / "registry.json")
    claims = []
    for r in rows:
        k = r["id"]
        proposals = r["extensions"]
        counts = Counter(p["field"] for p in proposals)
        packages = [p["value"] for p in proposals if p["field"] == "software"]
        people = [a for s in packages for a in s["authors"]]
        first = people[0] if people else {}
        ex = r["external"]
        assert ex["profile"] == "ro-crate-1.2" and ex["severity"] == "REQUIRED"
        for ref in r["registry"]:
            if ref["provider"]:
                rec = registry[ref["doi"]]
                assert rec["provider"] == ref["provider"]
                assert any(
                    p["field"] == "relatedWork"
                    and p["value"]["doi"] == ref["doi"]
                    and p["evidence"][0]["record_sha256"] == rec["sha256"]
                    for p in proposals
                )
        claims.append(
            dict(
                project=k,
                independent=ex["valid"],
                checks=ex["executed"],
                skipped_checks=ex["skipped"],
                failed_checks=ex["failed"],
                context_nodes=r["nodes"],
                software_authors=len(people),
                software_orcids=len({x["@id"] for x in people if "@id" in x}),
                first_author_match=first.get("name") == authors[k]
                if k in authors
                else None,
                first_orcid_match=first.get("@id") == "https://orcid.org/" + orcids[k]
                if k in orcids
                else None,
                software_licenses=sum(bool(p.get("license")) for p in packages),
                licensed_data_files=counts["resourceLicense"],
                license_notices=counts["rightsNotice"],
                dois=len(r["registry"]),
                crossref=sum(x["provider"] == "crossref" for x in r["registry"]),
                datacite=sum(x["provider"] == "datacite" for x in r["registry"]),
                missing_dois=sum(not x["provider"] for x in r["registry"]),
                workflow_targets=counts["workflow"],
                recorded_runs=counts["execution"],
            )
        )
    output("whole/context-scores.csv", claims)
    return {r["project"]: r for r in claims}

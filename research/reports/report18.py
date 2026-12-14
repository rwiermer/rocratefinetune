"""Generate an offline, filterable comparison of held-out article predictions."""

import html
import json

from research.paths import DATA

ARTICLES = DATA / "articles"


def read(p):
    return json.loads((ARTICLES / p).read_bytes())


def lines(p):
    return [json.loads(s) for s in (ARTICLES / p).read_text().splitlines()]


def render():
    e = html.escape
    scores = read("comparison.json")
    sources = {r["pmcid"]: r for r in read("sources.json")}
    preds = {r["sha256"]: r for r in lines("predictions.jsonl")}
    out = [
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Crate Studio · Evidence benchmark</title>
<style>body{background:#f2f5f4;color:#163336;font:16px/1.5 system-ui;margin:auto;max-width:980px;padding:4vw}h1{font: bold clamp(30px,5vw,50px)/1.1 Georgia;margin:.4em 0}h2{font-size:21px}header{border-top:5px solid #027467;padding-top:18px}small,a{color:#246760}article{padding:18px 22px;background:white;border-left:4px solid #408e80;margin:14px 0;border-radius:4px}article[data-err="1"]{border-color:#b15b25}section{overflow:auto}table{border-collapse:collapse;width:100%;background:white}th,td{padding:10px;text-align:right;border-bottom:1px solid #dce5e4;white-space:nowrap}th:first-child,td:first-child{text-align:left}select,input{font:inherit;padding:8px;border:1px solid #b0c7c3;border-radius:5px;margin:6px 6px 6px 0;max-width:100%}summary{cursor:pointer;color:#285d57}footer{margin-top:24px;font-size:14px}</style>
<header><strong>CRATE STUDIO &nbsp; / &nbsp; 0.18</strong><h1>Which findings did we miss?</h1></header>
<p>Both classifiers see the same passages. The scores below treat a winning “finding” label as a positive. The project pilot uses provisional assistant judgements. Article and description labels come from text rules. None is independently adjudicated.</p>
<section><table><thead><tr><th>Evaluation set</th><th>Model</th><th>TP</th><th>FP</th><th>FN</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>"""
    ]
    for key, title in [
        ("pilot", "Project pilot"),
        ("articles", "Article body"),
        ("descriptions", "Descriptions"),
    ]:
        for version in ("v17", "v18"):
            d = scores[version][key]
            out.append(
                f"<tr><td>{title}</td><td>0.{version[1:]}</td><td>{d['tp']}</td><td>{d['predicted'] - d['tp']}</td><td>{d['n'] - d['tp']}</td><td>{d['precision']:.1%}</td><td>{d['recall']:.1%}</td><td><strong>{d['f1']:.1%}</strong></td></tr>"
            )
    out.append(
        """</tbody></table></section><h2>Held-out article sentences</h2><p>Inspect disagreements before treating them as errors. A method can contain a number, and a discussion can report earlier work. Orange marks a mismatch with the provisional role.</p><label>Show <select id="mode"><option value="all">All sentences</option><option value="change">Changed prediction</option><option value="err">Role mismatch in 0.18</option><option value="hard">Hard negatives</option><option value="miss">Missed findings in 0.18</option></select></label><input id="query" type="search" aria-label="Search passages" placeholder="Search text or source"><strong aria-live="polite" id="count"></strong>"""
    )
    for r in lines("sentences.jsonl"):
        if r["split"] != "test":
            continue
        p = preds[r["sha256"]]
        a = sources[r["pmcid"]]
        out.append(f"""<article data-err="{int(p["v18"] != r["role"])}" data-change="{int(p["v18"] != p["v17"])}" data-hard="{int(r["hard_negative"])}" data-miss="{int(r["role"] == "finding" and p["v18"] != "finding")}"><small>{e(a["topic"].upper())} &nbsp; / &nbsp; {e(r["heading"])}</small><p>{e(r["text"])}</p><strong>Weak label · {e(r["role"])}</strong> &nbsp; 0.17 · {e(p["v17"])} &nbsp; 0.18 · {e(p["v18"])}
<details><summary>Source and selection rule</summary>{e(r["cue"].replace("_", " "))} · {e(a["pmcid"])}<br><a href="https://doi.org/{e(a["doi"])}">{e(a["title"])}</a><br>{e(", ".join(a["authors"]))} · {e(a["copyright"])}</details></article>""")
    out.append("""<footer>Source articles via Europe PMC under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Excerpts were segmented and whitespace and citation formatting normalized. Automatic labels were added.</footer>
<script>const mode=document.querySelector('#mode'),query=document.querySelector('#query');function update(){let n=0;for(const card of document.querySelectorAll('article')){card.hidden=(mode.value!=='all'&&card.dataset[mode.value]!=='1')||!card.textContent.toLowerCase().includes(query.value.toLowerCase());if(!card.hidden)n++}document.querySelector('#count').textContent=n+' shown'}mode.onchange=query.oninput=update;update()</script></html>""")
    (ARTICLES / "Evidence-benchmark-0.18.html").write_text("".join(out))


if __name__ == "__main__":
    render()

"""Generate an offline scientific evidence report. Pinned source links require a network."""

import csv
import html
import json
from pathlib import Path

s = Path(__file__).parent / "science"
r = json.loads((s / "results.json").read_text())


def load(name):
    with (s / name).open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def link(row):
    return (
        '<a rel="noopener" target="_blank" href="'
        + html.escape(row["source"])
        + '">'
        + html.escape(row["project"])
        + " · L"
        + row["line"]
        + "</a>"
    )


page = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Crate Studio · Claims audit</title><style>
body{background:#f4f6fb;color:#202942;font:15px/1.6 system-ui;margin:0}main{max-width:1050px;margin:auto;padding:20px}section,header{background:white;border:1px solid #e0e5ee;padding:24px;border-radius:16px;margin-bottom:16px}header{background:#191d39;color:#fff}h1{font-size:clamp(28px,4vw,40px);line-height:1.2;letter-spacing:-1px;margin:12px 0}header small{color:#c1b6ff;letter-spacing:1.3px}h2{font-size:21px;margin:0}p{margin:8px 0 16px}.note{border-left:4px solid #e19d44;background:#fff6e8;padding:12px}.scroll{overflow:auto;max-height:520px}table{width:100%;border-collapse:collapse;font-size:14px;white-space:nowrap}td,th{border-bottom:1px solid #e4e6f0;text-align:right;padding:10px}th{position:sticky;top:0;background:#f1f3fa}td:first-child,th:first-child{text-align:left}a{color:#533cb4}tr:hover{background:#f7f6ff}.missing{color:#9e4b0d}.attached{color:#067666}select{font:inherit;padding:5px;border:1px solid #bfc6dc;border-radius:8px;margin:10px}small{color:#596786}td.reason{white-space:normal;text-align:left;min-width:190px}
</style><main><header><small>CRATE STUDIO 0.16 &nbsp; / &nbsp; PILOT EVALUATION</small>
<h1>Can we trace a published finding to its evidence?</h1>
<p>52 selected passages · 8 projects · 16 figure and table references</p></header>
<section><h2>Finding or other text?</h2>
<p class="note">The assistant assigned provisional labels to 28 findings and 24 other passages. The detector was refined on this set. Independent reviewers have not verified these labels.</p>
<div class="scroll"><table><thead><tr><th>Decision rule</th><th>Correct findings</th><th>False alerts</th><th>Missed</th><th>Precision</th><th>Recall</th></tr></thead><tbody>"""
for key, title in [
    ("candidate", "Candidate retrieval"),
    ("model", "Qwen on all 52 passages"),
    ("retrieved_model", "Retrieved and preferred by Qwen"),
]:
    a = r[key]
    page += f"<tr><td>{title}</td><td>{a['tp']}</td><td>{a['fp']}</td><td>{a['fn']}</td><td>{a['precision']:.1%}</td><td>{a['recall']:.1%}</td></tr>"
page += """</tbody></table></div><p>The local model favored finding for 16 of 24 other passages. The interface keeps all retrieved candidates and lets a reviewer decide. Model preference is a two-label comparison, not calibrated confidence.</p>
<small>The combined row uses the recorded model outputs on the labeled passages. Live projects score at most 24 candidates and can have additional passages beyond this evaluation.</small></section>
<section><h2>Reference resolution</h2><p>All 16 selected references matched the expected path and attachment status. Eight targets were absent from the source trees. Some may be generated at render time. An attached figure still requires scientific review.</p>
<div class="scroll"><table><thead><tr><th>Source</th><th>Reference</th><th>Target</th><th>Status</th></tr></thead><tbody>"""
for v in load("links.csv"):
    page += f"""<tr><td>{link(v)}</td><td>{html.escape(v["reference"])}</td><td>{html.escape(v["target"])}</td><td class="{v["observed"]}">{v["observed"]}</td></tr>"""
page += """</tbody></table></div></section><section><h2>Inspect the passage decisions</h2><p>Open the linked source at its pinned revision to check the surrounding context.</p>
<label>Show<select onchange="for(const row of document.querySelectorAll('#passages tr'))row.hidden=!!this.value&&!row.classList.contains(this.value)"><option value="">All passages</option><option value="miss">Retrieval misses</option><option value="error">Model disagreements</option><option value="positive">Provisional findings</option></select></label>
<div class="scroll"><table><thead><tr><th>Source</th><th>Rationale</th><th>Label</th><th>Retrieved</th><th>Model</th></tr></thead><tbody id="passages">"""
for v in load("passages.csv"):
    yes = v["finding"] == "True"
    tags = (
        ("positive " if yes else "")
        + ("miss " if yes and v["candidate"] == "False" else "")
        + ("error" if v["model"] != v["finding"] else "")
    )
    page += f"""<tr class="{tags}"><td>{link(v)}</td><td class="reason">{html.escape(v["reason"])}</td><td>{"finding" if yes else "other"}</td><td>{v["candidate"]}</td><td>{"finding" if v["model"] == "True" else "other"}</td></tr>"""
(s / "report.html").write_text(
    page + "</tbody></table></div></section></main></html>", encoding="utf8"
)

const $ = (q) => document.querySelector(q),
  dialog = $("dialog"),
  main = $("main");
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const paths = {
  folder: "M2 6Q2 4 4 4H9L11 7H20Q22 7 22 9V18Q22 20 20 20H4Q2 20 2 18Z",
  file: "M5 2H14L19 7V22H5ZM14 2V8H19M9 12H15M9 16H15",
  edit: "M4 16L17 3L21 7L8 20L3 21ZM14 6L18 10",
  spark: "M10 4Q10 13 2 13Q10 13 10 22Q10 13 18 13Q10 13 10 4ZM19 2V8M16 5H22",
  search: "M17 17L22 22M19 11A8 8 0 1 1 3 11A8 8 0 1 1 19 11",
  download: "M12 3V15M7 10L12 15L17 10M3 16V21H21V16",
  trash: "M3 6H21M6 6L7 21H17L18 6M9 6V3H15V6M10 10V17M14 10V17",
  chart: "M4 19V12M11 19V5M18 19V9",
  list: "M3 5H5M9 5H21M3 12H5M9 12H21M3 19H5M9 19H21",
};
const icon = (k) =>
  `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
const titles = {
  name: "Project title",
  description: "Description",
  datePublished: "Publication date",
  license: "License",
  domain: "Research domain",
  method: "Research method",
  author: "Additional creator",
  datasetCredit: "Dataset creators",
  resourceLicense: "File license",
  relatedWork: "Related work",
};
const label = (k) => titles[k] || k[0].toUpperCase() + k.slice(1);
let projects = [],
  model = false,
  job,
  d,
  x,
  id,
  tab = 0,
  active = "name",
  dirty = false,
  timer,
  toastTime;
const chip = (v, c = "") => `<b class="${c}">${esc(v)}</b>`;
const btn = (a, t, c = "plain") =>
  `<button data-act="${a}" class="${c}">${t}</button>`;
const accepted = (p) => d.accepted.includes(p.id);
const number = (v) => (v * 100).toFixed(1) + "%";
const size = (n) =>
  n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KB"
      : (n / 1048576).toFixed(1) + " MB";
const json = (v) => esc(JSON.stringify(v, null, 2));
const missing = () => Object.keys(d.fields).filter((k) => !d.fields[k].trim());
const getProp = (key) => x.proposals.find((p) => p.id === Number(key));
async function api(url, obj, headers = {}) {
  const raw = obj instanceof Blob;
  const r = await fetch(
    "/" + url,
    obj
      ? {
          method: "POST",
          headers: {
            "X-Studio": "1",
            "Content-Type": raw
              ? "application/octet-stream"
              : "application/json",
            ...headers,
          },
          body: raw ? obj : JSON.stringify(obj),
        }
      : {},
  );
  const v = await r.json();
  if (!r.ok) throw Error(v.error);
  return v;
}
function notice(msg) {
  if (dialog.open) {
    $("#error").textContent = msg;
    return;
  }
  const t = $("#toast");
  t.hidden = false;
  t.textContent = msg;
  clearTimeout(toastTime);
  toastTime = setTimeout(() => (t.hidden = true), 4500);
}
function modal(title, body) {
  dialog.innerHTML = `<div class="spread"><h2>${title}</h2>${btn("close", "Close ×")}</div>${body}<div id="error" class="error" role="alert"></div>`;
  if (!dialog.open) dialog.showModal();
}
function bar() {
  $("#bar").innerHTML =
    `<div class="row muted crumb">Workspace &nbsp; / &nbsp; <strong>Metadata review</strong></div><div class="actions">${d ? `<small>${dirty ? "Unsaved changes" : d.approved ? "Approved" : d.rev ? "Saved · v" + d.rev : "Draft"}</small>${btn("save", "Save draft", "")}${btn("export", icon("download") + (d.approved && !dirty ? "Downloads" : "Review & export"), "primary")}` : ""}${job && ["ready", "failed"].includes(job.phase) ? btn("delete", icon("trash") + "<span hidden>Delete project</span>").replace("<button", '<button title="Delete project" aria-label="Delete project"') : ""}</div>`;
}
async function load(key) {
  clearTimeout(timer);
  const list = await api("projects");
  projects = list.projects;
  model = list.model;
  id = key || projects[0]?.id;
  $("nav").innerHTML = projects
    .map((p) =>
      btn(
        "project:" + p.id,
        icon("folder") + `<span title="${esc(p.name)}">${esc(p.name)}</span>`,
        id === p.id ? "active" : "",
      ),
    )
    .join("");
  job = id ? await api("job/" + id) : null;
  d = job?.draft;
  x = job?.data;
  dirty = false;
  tab = 0;
  active = "name";
  bar();
  if (!job) {
    main.innerHTML =
      "<h2>No projects yet</h2><p>Start a new extraction to review your first project.</p>";
    return;
  }
  if (!d) {
    main.innerHTML = `<h1>${esc(job.name)}</h1><p class="${job.phase === "failed" ? "error" : "busy"}">${esc(job.label)}</p>`;
    if (job.phase !== "failed")
      timer = setTimeout(() => load(id).catch((e) => notice(e.message)), 850);
    return;
  }
  render();
}
function badge(k) {
  const value = d.fields[k] ?? d.extras[k];
  return !value.trim()
    ? chip(
        x.candidates[k]?.length > 1 ? "Conflicting sources" : "Needs input",
        "amber",
      )
    : value !== x.fields[k]
      ? chip("Edited")
      : chip("Direct source", "green");
}
function field(k) {
  const value = d.fields[k] ?? d.extras[k],
    hint =
      {
        license: "Enter license or URL",
        datePublished: "YYYY-MM-DD",
        author: "Full name",
      }[k] || "Enter " + label(k).toLowerCase();
  return `<div class="field" data-key="${k}"><div class="spread"><label for="${k}">${label(k)}</label><div class="row"><span id="badge-${k}">${badge(k)}</span>${btn("source:" + k, icon("search") + " Evidence")}</div></div>${k === "description" ? `<textarea id="${k}" data-field="${k}" rows="4">${esc(value)}</textarea>` : `<input id="${k}" data-field="${k}" value="${esc(value)}" placeholder="${hint}">`}</div>`;
}
function metadata() {
  return `<section class="panel"><div class="spread"><h2>Required metadata</h2><small id="count"></small></div>${Object.keys(d.fields).map(field).join("")}<details id="manual"><summary>Add creator, domain or method</summary><p>Manual tags replace suggestions for that field.</p>${Object.keys(d.extras).map(field).join("")}</details></section>`;
}
function card(p) {
  const k = p.field,
    i = p.id,
    v = d.edits[i] ?? p.value;
  let body = `<pre>${json(v)}</pre>`;
  if (["description", "method", "domain", "resourceLicense"].includes(k))
    body = `<textarea aria-label="${label(k)}" data-edit="${i}" rows="2" style="min-height:44px">${esc(v)}</textarea>`;
  if (["software", "datasetCredit", "relatedWork", "citation"].includes(k)) {
    body = ["name", "license"]
      .filter((a) => (a === "name" ? k !== "datasetCredit" : k === "software"))
      .map(
        (a) =>
          `<input aria-label="${a}" placeholder="${a}" data-edit="${i}" data-attr="${a}" value="${esc(v[a])}">`,
      )
      .join("");
    body +=
      (v.authors || [])
        .map(
          (a, j) =>
            `<div class="row"><select aria-label="Creator type" data-edit="${i}" data-person="${j}" data-attr="@type"><option>Person</option><option ${a["@type"] === "Organization" ? "selected" : ""}>Organization</option></select>${btn("remove:" + i + ":" + j, "Remove")}</div>${["name", "@id"].map((f) => `<input data-edit="${i}" data-person="${j}" data-attr="${f}" placeholder="${f === "name" ? "Full name" : "ORCID (optional)"}" aria-label="${f}" value="${esc(a[f])}">`).join("")}`,
        )
        .join("") + btn("add:" + i, "＋ Add creator");
  }
  return `<section class="panel card wrap" data-key="${i}"><div class="spread"><h3>${esc(label(k))} ${esc((p.directions || []).join(" / "))}</h3><label class="row"><input type="checkbox" data-accept="${i}" ${accepted(p) ? "checked" : ""}>Include</label></div><small>${esc(p.subject)}</small>${body}<div class="spread">${btn("source:" + i, icon("search") + " Evidence")}${btn("reset:" + i, "Reset")}</div></section>`;
}
let report;
const states = {
  gap: ["Gap", "amber"],
  review: ["Review", ""],
  met: ["Met", "green"],
  pending: ["Pending", "gray"],
};
async function quality() {
  const target = $("#quality");
  if (!target) return;
  target.innerHTML =
    '<p class="busy">Inspecting selected metadata and file evidence…</p>';
  try {
    const result = await api("assessment", { id, draft: d });
    if (target !== $("#quality")) return;
    report = result;
    const { checks, counts, stage, available_runs } = report;
    const run = available_runs?.[0];
    const cards = Object.keys(states)
      .map((status) =>
        checks
          .filter((c) => c.status === status)
          .map(
            (c) =>
              `<article class="criterion"><div class="spread"><h3>${esc(c.title)}</h3>${chip(...states[c.status])}</div>
 <p>${esc(c.guidance)}</p>
 ${c.status === "gap" && c.evidence.length ? `<blockquote>${esc(c.evidence[0])}</blockquote>` : ""}
 ${c.id === "trace" && run ? btn("jump:" + run, icon("search") + " Review detected run") : ""}
 ${c.evidence.length ? `<details><summary>Evidence · ${c.evidence_count}</summary><pre>${esc(c.evidence.join("\n"))}</pre>${c.evidence_count > c.evidence.length ? "<small>Showing the first 12 entries</small>" : ""}</details>` : "<small>No matching evidence detected</small>"}</article>`,
          )
          .join(""),
      )
      .join("");
    target.innerHTML = `<div class="grid"><section class="panel"><div class="spread"><h2>Reproducibility checks</h2>${chip(stage === "draft" ? "Draft preview" : "Export · v" + report.revision)}</div>${cards}</section>
 <div class="sticky"><section class="panel"><h2 class="row">${icon("chart")} Evidence summary</h2>
 <div class="spectrum">${Object.keys(states)
   .map(
     (k) =>
       '<div class="stripe ' +
       k +
       '" style="flex:' +
       (counts[k] || 0) +
       '"></div>',
   )
   .join("")}</div>
 ${Object.entries(states)
   .map(
     ([k, v]) =>
       '<div class="spread tally">' +
       chip(...v) +
       "<strong>" +
       (counts[k] || 0) +
       "</strong></div>",
   )
   .join("")}
 <p>${stage === "draft" ? "This preview uses the current selections. Approval checks the exported files and records the final report." : "The report reflects the exported crate at approval time."}</p>
 ${btn("report", icon("download") + " Download report · JSON", "primary")}</section>
 <section class="panel"><h2>Independent reproduction</h2>${chip("Unverified", "gray")}<p>These checks do not execute code. Compare a separate run against the recorded outputs with the CLI.</p><pre>crateprep assess CRATE --compare RERUN</pre><small>Computational profile v${esc(report.profile.split("/").pop())} · ${checks.length} checks</small></section></div></div>`;
  } catch (e) {
    target.textContent = e.message;
  }
}

function traceView(t) {
  if (!t) return "<small>Start a new review to trace this claim.</small>";
  const v=t.values;
  const steps=t.steps.map(s=>`<li><small>${s.kind==="record"?"Recorded action "+esc(s.action):"Static file access"}</small>
  <div>${s.inputs.map(p=>esc(p)+(s.reads[p]?" · "+esc(s.reads[p]):"")).join("<br>")||"Unknown input"}</div>
  <div><strong>↳ ${esc(s.script||"Unknown instrument")}</strong>${s.write?" · "+esc(s.write):""}</div>
  <div>↳ ${esc(s.output)}</div></li>`).join("");
  const values=v.cells.map(c=>`<div class="rule"><strong>${esc(c.group?c.key+" "+c.group+" · "+c.metric:c.metric)}</strong>
  <div class="spread"><span>Reported ${esc(c.claimed)} ${esc(c.claim_unit)}</span><span>File ${esc(c.observed)} ${esc(c.output_unit)}</span>${chip(c.status,c.status==="match"?"green":"amber")}</div>
  <small>${esc(t.output)} · record ${c.row} ${c.column?"· "+esc(c.column):""}</small>
  ${c.recalculation ? `<div class="calc">${c.recalculation.status==="unchecked"?esc(c.recalculation.reason):`Unweighted mean of ${c.recalculation.count} input rows · <strong>${esc(c.recalculation.mean)}</strong> ${chip(c.recalculation.status,c.recalculation.status==="match"?"green":"amber")}<br><small>${esc(c.recalculation.source)} · ${esc(c.recalculation.column)}</small>`}</div>`:""}</div>`).join("");
  return `<div class="spread"><h3>Evidence chain</h3>${chip(label(t.status),t.status==="recorded"?"green":"amber")}</div>
  ${steps?`<ol>${steps}</ol>`:""}${t.selection==="reviewer"?"<small>Supporting file selected by reviewer</small>":""}
  ${t.issues.map(i=>`<p>${esc(i)}</p>`).join("")}
  ${t.output?`<div class="row"><strong>Value check</strong>${chip(label(v.status.replaceAll("_"," ")),v.status==="match"?"green":"amber")}</div>${values}${v.reason?`<p>${esc(v.reason)}</p>`:""}`:""}`;
}
let traceRequest=0;
async function refreshTraces(){
 const target=$("#trace-summary");
 if(!target)return;
 const seq=++traceRequest;
 target.textContent="Checking file evidence…";
 try {
  const {science}=await api("assessment",{id,draft:d});
  if(target!==$("#trace-summary")||seq!==traceRequest)return;
  const summary=science.verification;
  if(!summary){target.textContent="Saved before version 0.19. Start a new extraction.";return}
  const n=summary.counts;
  const gaps=(n.incomplete||0)+(n.unresolved||0);
  target.innerHTML=`<strong>${n.recorded||0} recorded · ${n.inferred||0} inferred · ${gaps} gap${gaps===1?"":"s"}</strong><p>Contradictions · ${n.contradiction||0}<br>Differences with missing units · ${n.numeric_difference||0}<br>Recalculated means that differ · ${n.mean_disagreements||0}</p><small>${esc(summary.scope)}</small>${summary.integrity==="gap"?"<p>File integrity failed. Check the original files.</p>":""}`;
  science.claims.forEach((c,i)=>{$("#chain-"+i).innerHTML=traceView(c.trace)});
 }catch(e){if(seq===traceRequest)target.textContent=e.message;}
}

function sciencePanel() {
  const s = x.science;
  if (!s)
    return '<section class="panel">Start a new extraction to review claims in this older project.</section>';
  const location = (c) =>
    `<div class="source">${icon("file")} ${esc(c.path)} ${c.page ? "· page " + c.page : ""} · L${c.line}</div>`;
  const choices = ["pending", "finding", "needs evidence", "exclude"];
  const cards = s.claims
    .map((c, i) => {
      const r = d.claim_review?.[c.id] || {};
      return `<article class="panel wrap"><div class="spread"><h2>Passage ${i + 1}</h2>${c.model_preference != null ? chip("Binary · " + (c.model_preference >= 0.5 ? "finding" : "other") + " " + number(Math.max(c.model_preference, 1 - c.model_preference))) : chip(c.signal === "wording" ? "Result wording" : c.signal === "section" ? "Results section" : "Reference", "gray")}</div>
 ${
   c.role_scores
     ? `<details><summary>Passage role · ${esc(c.role)} ${number(c.role_scores[c.role])}</summary><p>${Object.entries(
         c.role_scores,
       )
         .map(([k, v]) => chip(k + " " + number(v), "gray"))
         .join(" ")}</p></details>`
     : ""
 }
 ${c.disagreement ? chip("Models disagree · check the passage", "amber") : ""}
 ${location(c)}<blockquote>${esc(c.quote)}</blockquote>
 ${c.quantities?.length ? `<div class="row"><small>Quantities</small> ${c.quantities.map((q) => chip(q.text, "gray")).join(" ")}</div>` : ""}
 ${c.links.map((l) => `<div class="row rule">${chip(l.status, l.status === "attached" ? "green" : l.status === "definition" ? "gray" : "amber")}<strong>${esc(l.reference)}</strong><small>${l.definition_line ? "L" + l.definition_line + " · " : ""}${esc(l.path === l.reference ? "" : l.path || l.requested || (l.suggested_path ? "Possible file · " + l.suggested_path : "No file resolved"))}</small></div>`).join("")}
 ${c.assertions.map((a) => `<details><summary>Assertion · ${esc(a.relation || "review")} · ${esc(a.test)}:${a.line}</summary><pre>${esc(a.excerpt)}</pre><small>Comparison concerns the expected literal only. Shared numbers · ${esc(a.shared_literals.join(", ") || "none")}</small></details>`).join("")}
 <section class="trace" id="chain-${i}"></section>
 ${c.guidance.map((g) => `<p>${esc(g)}</p>`).join("")}
 <div class="rule"><label>Reviewer decision<select aria-label="Reviewer decision" data-claim="${c.id}" data-keyname="status">${choices.map((k) => `<option value="${k}" ${k === r.status ? "selected" : ""}>${label(k)}</option>`).join("")}</select></label>
 <label>Supporting file <small> · optional</small><input list="inventory" data-claim="${c.id}" data-keyname="output" value="${esc(r.output)}" placeholder="Choose an inventoried path"></label>
 <label>Review note<textarea style="min-height:60px" rows="2" maxlength="4000" data-claim="${c.id}" data-keyname="note" placeholder="Record your reasoning or a missing step">${esc(r.note)}</textarea></label></div></article>`;
    })
    .join("");
  return `<datalist id="inventory">${x.inventory.map((f) => `<option value="${esc(f.path)}"></option>`).join("")}</datalist>
 <div class="grid"><div>${cards || '<section class="panel"><h2>No candidate passages</h2><p>Check that an appropriate README or manuscript is attached. No findings were inferred.</p></section>'}</div>
 <div class="sticky"><section class="panel"><h2>Scientific evidence</h2><p>${s.documents.length} documents · ${s.claims.length} candidates</p><p>${esc(s.scope)}</p>
 ${s.role_adapter ? `<p>Role classifier ${esc(s.role_adapter.version)} · ${s.claims.filter(c=>c.disagreement).length} disagreements</p>` : ""}
 ${s.model ? "<p>The binary model flags possible findings. The optional role adapter classifies the passage independently. Scores are uncalibrated.</p>" : ""}
 <div class="rule" id="trace-summary" aria-live="polite"></div>
 ${btn("trace","Refresh evidence")}<br>
 <small>Assertion labels compare expected values only. Tests have not been run.</small><br><small>Save draft to keep decisions. The JSON report includes your notes and source excerpts. They stay outside the published crate.</small>
 <div class="rule">${btn("claimreport", icon("download") + " Download review · JSON", "primary")}</div>
 ${s.warnings.length ? `<details><summary>Scan notes · ${s.warnings.length}</summary><pre>${esc(s.warnings.join("\n"))}</pre></details>` : ""}</section>
 <section class="panel"><h2>Method questions · ${s.methods.length}</h2><p>Check the surrounding text before treating these as omissions.</p>
 ${s.methods.map((m) => `<details open><summary>${esc(m.suggestion)}</summary>${location(m)}<blockquote>${esc(m.quote)}</blockquote></details>`).join("")}</section></div></div>`;
}

function render() {
  bar();
  const warnings = [...x.skipped_or_warned, ...(x.metadata_warnings || [])];
  main.innerHTML = `<div class="row"><h1 id="heading">${esc(d.fields.name || job.name)}</h1>${job.kind === "sample" ? chip("Demo") : ""}</div>
 <div class="row stats"><span>${icon("folder")} ${x.files} files · ${size(x.bytes)}</span><span>${icon("spark")} ${esc(x.mode)}</span><span id="included"></span></div>
 ${warnings.length ? `<details><summary>${warnings.length} extraction notices</summary><pre>${json(warnings)}</pre></details>` : ""}
 <div class="tabs">${["Metadata", "Suggestions", "Files", "Reproducibility", "Claims"].map((t, j) => btn("tab:" + j, icon(["list", "spark", "file", "chart", "search"][j]) + t + (j && j < 3 ? chip(j === 1 ? x.proposals.length : x.files, j === tab ? "" : "gray") : ""), j === tab ? "active" : "")).join("")}</div>
 ${tab === 4 ? sciencePanel() : tab === 3 ? '<div id="quality"></div>' : `<div class="grid"><div>${tab === 0 ? metadata() : tab === 1 ? `<p>Include the suggestions you want to export. Editing a suggestion includes it automatically.</p><input type="search" id="find" placeholder="Filter suggestions by field, file or value" aria-label="Filter suggestions" style="margin-bottom:14px">${x.proposals.map(card).join("") || "<p>No suggestions found.</p>"}${x.withheld?.length ? `<details><summary>Withheld suggestions</summary><pre>${json(x.withheld)}</pre></details>` : ""}` : `<section class="panel"><h2>Project files</h2><p>All listed files will be included in the exported crate.</p><input type="search" id="filter" placeholder="Filter files" aria-label="Filter files">${x.inventory.map((f, i) => `<button class="file" data-key="f${i}" data-act="source:f${i}"><span class="spread"><span class="wrap">${icon("file")} ${esc(f.path)}</span><small>${size(f.size)}</small></span></button>`).join("")}</section>`}</div><div class="sticky"><section class="panel" id="evidence"></section>${scores()}</div></div>`}`;
  update();
  if (tab === 4) return refreshTraces();
  if (tab === 3) {
    quality();
    return;
  }
  show(active);
}
function scores() {
  const arr = x.model_decisions || [];
  return `<section class="panel"><h2 class="row">${icon("chart")} Model confidence</h2>${arr
    .map((r, j) => {
      if (!r.field) return "<p>" + esc(r.reason) + "</p>";
      const p = x.proposals.find(
        (p) => p.field === r.field && p.value === r.raw,
      );
      return `<button class="score" ${p ? 'data-act="jump:' + p.id + '"' : "disabled"}><div class="spread"><small>${esc(label(r.field))}</small><small>Threshold ${number(r.threshold)}</small></div><div class="spread"><span>${esc(r.raw)}${r.selected === r.raw ? "" : " · withheld"}</span><strong>${number(r.confidence)}</strong></div><div class="meter ${j ? "blue" : ""}"><div style="width:${number(r.confidence)}"></div></div></button>`;
    })
    .join(
      "",
    )}<div class="rule"><small>${arr.length ? (job.kind === "sample" ? "Recorded demo scores. " : "") + "Scores reflect model preference for the original label, not verified accuracy." : "No model scores available. Rule matches have no numeric confidence."}</small></div></section>`;
}
function show(key, scroll = false) {
  active = key;
  document
    .querySelectorAll("[data-key]")
    .forEach((n) => n.classList.toggle("selected", n.dataset.key === key));
  const p = getProp(key),
    file = key.startsWith("f") ? x.inventory[Number(key.slice(1))] : null;
  const evidence = file
    ? [...x.citations, ...x.packet].filter((c) => c.path === file.path)
    : p
      ? p.evidence
      : x.citations.filter((c) => c.subject === "./" && c.field === key);
  const title = file ? file.path : label(p?.field || key);
  $("#evidence").innerHTML =
    `<h2 class="row">${icon("search")} Evidence</h2><div class="spread wrap"><strong>${esc(title)}</strong>${file ? "" : p ? chip(p.origin || "Rule match", "gray") : badge(key)}</div>
 ${file ? `<p>${esc(file.format)} · ${size(file.size)}</p><code>${esc(file.sha256)}</code>` : ""}
 ${
   evidence
     .map((e) => {
       const src = x.packet.find(
         (a) => a.path === e.path && a.location === e.location,
       );
       return `<div class="source">${icon("file")} ${esc(e.path)} &nbsp; <small>${esc(e.location)}</small></div><blockquote>${esc(e.text || e.value || src?.text || e.match || e.rule || "Source reference")}</blockquote>${e.rule ? chip(e.rule, "gray") : ""}${!p && !file && e.value && x.candidates[key]?.length > 1 ? btn("use:" + key + ":" + x.candidates[key].indexOf(e.value), "Use this value") : ""}${e.sha256 ? `<details><summary>Source SHA-256</summary><code>${esc(e.sha256)}</code></details>` : ""}`;
     })
     .join("") ||
   "<p>No direct evidence found. Check the original project before entering a value.</p>"
 }
 ${p ? `<details><summary>Original suggestion</summary><pre>${json(p)}</pre></details>` : !file && (d.fields[key] ?? d.extras[key]) !== (x.fields[key] || "") ? btn("restore:" + key, "Restore original") : ""}`;
  if (scroll && innerWidth <= 940)
    $("#evidence").scrollIntoView({ block: "start" });
}
function update() {
  bar();
  $("#included").textContent =
    d.accepted.length + " of " + x.proposals.length + " suggestions included";
  if ($("#count"))
    $("#count").textContent = 4 - missing().length + " of 4 complete";
  $("#heading").textContent = d.fields.name || job.name;
}

function include(p, on) {
  d.accepted = d.accepted.filter((i) => {
    const q = getProp(i);
    return (
      i !== p.id &&
      !(
        on &&
        ["domain", "method", "description", "resourceLicense"].includes(
          p.field,
        ) &&
        q.field === p.field &&
        q.subject === p.subject
      )
    );
  });
  if (on) {
    d.accepted.push(p.id);
    if (["domain", "method"].includes(p.field)) d.extras[p.field] = "";
  }
  document
    .querySelectorAll("[data-accept]")
    .forEach((n) => (n.checked = d.accepted.includes(+n.dataset.accept)));
}
function mutable(p) {
  return (d.edits[p.id] ??= structuredClone(p.value));
}
main.addEventListener("focusin", (e) => {
  const el = e.target.closest("[data-key]");
  if (el && el.dataset.key !== active) show(el.dataset.key);
});
main.oninput = (e) => {
  const n = e.target,
    { field, accept, edit, attr, person } = n.dataset;
  if (n.dataset.claim) {
    d.claim_review ??= {};
    const r = (d.claim_review[n.dataset.claim] ??= {});
    r[n.dataset.keyname] = n.value;
    if(n.dataset.keyname==="output"){
      traceRequest++;
      $("#trace-summary").textContent="Supporting file changed. Refresh evidence to check it.";
      n.closest("article").querySelector(".trace").textContent="Awaiting refresh";
    }
    dirty = true;
    bar();
    return;
  }
  if (n.id === "find") {
    document.querySelectorAll(".card").forEach((card) => {
      const p = getProp(card.dataset.key);
      card.hidden = ![
        label(p.field),
        p.subject,
        JSON.stringify(d.edits[p.id] ?? p.value),
      ]
        .join(" ")
        .toLowerCase()
        .includes(n.value.toLowerCase());
    });
    return;
  }
  if (n.id === "filter") {
    document
      .querySelectorAll(".file")
      .forEach(
        (f) =>
          (f.style.display = f.textContent
            .toLowerCase()
            .includes(n.value.toLowerCase())
            ? ""
            : "none"),
      );
    return;
  }
  if (field) {
    const obj = field in d.fields ? d.fields : d.extras;
    obj[field] = n.value;
    if (obj === d.extras && n.value.trim())
      d.accepted = d.accepted.filter((i) => getProp(i).field !== field);
    $("#badge-" + field).innerHTML = badge(field);
    show(field);
  } else if (accept) include(getProp(accept), n.checked);
  else if (edit) {
    const p = getProp(edit);
    include(p, true);
    if (!attr) d.edits[edit] = n.value;
    else if (person === undefined) mutable(p)[attr] = n.value;
    else mutable(p).authors[person][attr] = n.value;
  } else return;
  dirty = true;
  update();
};
function downloads() {
  modal(
    "Reviewed crate",
    `<p>Revision ${d.rev} passed the built-in checks. Download the project, metadata or review record.</p><a class="primary" href="/download/${id}">${icon("download")} Download RO-Crate ZIP</a><a href="/metadata/${id}">ro-crate-metadata.json</a><a href="/audit/${id}">Review record · JSON</a>${btn("quality", "View reproducibility checks")}`,
  );
}
function discard() {
  return !dirty || confirm("Discard unsaved changes?");
}
let source;
function start() {
  source = null;
  modal(
    "New extraction",
    `<p>Choose a project folder or ZIP. A local copy of all uploaded files is kept until you delete the project. Remove secrets first.</p>
 <input id="folder" type="file" webkitdirectory multiple hidden><input id="zip" type="file" accept=".zip" hidden>
 <div class="row">${btn("folder", icon("folder") + " Choose folder", "")}${btn("zip", icon("file") + " Choose ZIP", "")}</div><p id="chosen">Up to 10,000 files · 512 MiB unpacked</p>
 <label><input id="package" type="checkbox">Treat the root as an R package</label>
 <label><input id="llm" type="checkbox" ${model ? "checked" : "disabled"}>Use local model</label>
 <small>${model ? "Uses the configured local weights." : "Start with --base to enable live model inference."}</small>
 ${btn("run", "Start extraction", "primary")}${btn("sample", "Run sample project")}</div>`,
  );

  for (const k of ["folder", "zip"])
    $("#" + k).onchange = (e) => {
      const files = Array.from(e.target.files);
      if (!files.length) return;
      const name =
        k === "folder"
          ? files[0].webkitRelativePath.split("/")[0]
          : files[0].name;
      source = { files, name, k };
      $("#chosen").textContent =
        name + " · " + size(files.reduce((a, f) => a + f.size, 0));
    };
}
async function action(a, k, j) {
  if (a === "close") return dialog.close();
  if (a === "new") return start();
  if (a === "folder" || a === "zip") return $("#" + a).click();
  if (a === "run" || a === "sample") {
    if (a === "run" && !source) throw Error("Choose a folder or ZIP first.");
    if (!discard()) return;
    let result;
    if (a === "sample") result = await api("sample", {});
    else {
      const { files, name, k } = source;
      const body =
        k === "zip"
          ? files[0]
          : new Blob([
              JSON.stringify(
                files.map((f) => ({
                  path: f.webkitRelativePath.split("/").slice(1).join("/"),
                  size: f.size,
                })),
              ) + "\n",
              ...files,
            ]);
      $("#chosen").textContent = "Copying project…";
      result = await api(k, body, {
        "X-Name": encodeURIComponent(name),
        "X-Package": +$("#package").checked,
        "X-Model": +$("#llm").checked,
      });
    }
    dialog.close();
    source = null;
    return load(result.id);
  }
  if (a === "delete") {
    if (!confirm("Delete this local project copy and its saved review?"))
      return;
    await api("delete", { id });
    return load();
  }
  if (a === "project") {
    if (discard()) await load(k);
    return;
  }
  if (a === "trace") return refreshTraces();
  if (a === "report" || a === "claimreport") {
    const data =
      a === "claimreport"
        ? {
            ...(await api("assessment",{id,draft:d})).science,
            review: d.claim_review || {},
            stage: dirty ? "unsaved" : d.approved ? "approved" : "draft",
            revision: d.rev,
          }
        : report;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
    );
    link.download =
      (a === "claimreport" ? "claims-" : "reproducibility-") +
      data.stage +
      ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    return;
  }
  if (a === "quality") {
    dialog.close();
    a = "tab";
    k = "3";
  }
  if (a === "source") return show(k, true);
  if (a === "tab" || a === "jump") {
    tab = a === "jump" ? 1 : +k;
    active =
      a === "jump"
        ? k
        : tab === 0
          ? "name"
          : tab === 2
            ? "f0"
            : String(x.proposals[0]?.id || "name");
    render();
    if (a === "jump") $(".card.selected")?.scrollIntoView({ block: "center" });
    return;
  }
  if (a === "use") {
    d.fields[k] = x.candidates[k][Number(j)];
    dirty = true;
    active = k;
    render();
    return;
  }
  if (a === "restore") {
    const obj = k in d.fields ? d.fields : d.extras;
    obj[k] = x.fields[k] || "";
    dirty = true;
    render();
    return;
  }
  if (["add", "remove", "reset"].includes(a)) {
    const p = getProp(k);
    if (a === "reset") {
      delete d.edits[k];
      include(p, false);
    } else {
      const authors = (mutable(p).authors ??= []);
      if (a === "add") authors.push({ name: "", "@type": "Person" });
      else authors.splice(+j, 1);
      include(p, true);
    }
    dirty = true;
    active = k;
    render();
    return;
  }
  if (a === "export") {
    if (d.approved && !dirty) return downloads();
    if (missing().length) {
      tab = 0;
      active = missing()[0];
      render();
      $("#" + active).focus();
      return notice(
        "Complete " + missing().map(label).join(", ") + " before approval.",
      );
    }
    return modal(
      "Review & export",
      `<p>${x.files} files and ${d.accepted.length} selected suggestions will be included. Unchecked suggestions are omitted.</p><div class="wrap">${Object.entries(
        { ...d.fields, ...d.extras },
      )
        .filter(([k, v]) => v.trim())
        .map(([k, v]) => `<strong>${label(k)}</strong><p>${esc(v)}</p>`)
        .join("")}</div>
 ${d.accepted.length ? `<details><summary>Included suggestions</summary>${d.accepted.map((i) => `<strong>${esc(label(getProp(i).field))} · ${esc(getProp(i).subject)}</strong><pre>${json(d.edits[i] ?? getProp(i).value)}</pre>`).join("")}</details>` : ""}
 <label><input type="checkbox" id="consent">I have reviewed the metadata and files for inclusion.</label>${btn("approve", "Approve & build crate", "primary")}`,
    );
  }
  if (a === "approve" || a === "save") {
    if (a === "approve" && !$("#consent").checked)
      throw Error("Confirm your review before building the crate.");
    if (a === "save" && d.approved && !dirty) return notice("Already approved");
    main.inert = true;
    try {
      d = await api(a === "approve" ? "approve" : "draft", { id, draft: d });
      dirty = false;
      bar();
      if (tab === 3) quality();
      if (tab === 4) refreshTraces();
      if (d.approved) downloads();
      else notice("Draft saved locally");
    } finally {
      main.inert = false;
    }
  }
}
let busy = false;
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) {
    const c = e.target.closest(".card");
    if (c) show(c.dataset.key);
    return;
  }
  if (busy) return;
  busy = true;
  try {
    await action(...b.dataset.act.split(":"));
  } catch (e) {
    notice(e.message);
  } finally {
    busy = false;
  }
});
window.onbeforeunload = (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
};
load().catch((e) => notice(e.message));

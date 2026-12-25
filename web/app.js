"use strict";
const $ = (id) => document.getElementById(id);
const db = JSON.parse($("data").textContent);
const { scope, cases, issues, counts } = db;
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const clean = (s) => s.replace(/[-_]/g, " ");
const total = cases.length,
  untested = counts.Untested || 0,
  passed = counts.Pass || 0,
  failed = counts.Fail || 0;
const active = issues.filter((i) => i.status === "Fail");
const severity = ["Critical", "High", "Medium", "Low"];

const grouped = severity.map(
  (s) => active.filter((i) => i.severity === s).length,
);
const fixed = issues.filter((i) => i.state === "Fixed").length;
const regressions = issues.filter((i) => i.state === "Regression").length;
const rate =
  total > untested
    ? ((100 * passed) / (total - untested)).toFixed(1) + "%"
    : "—";
const title = (i) => {
  const subject = clean(i.resource) + " " + clean(i.action);
  const relation =
    new Map([
      ["own", "own record"],
      ["team", "team record"],
      ["external", "other tenant"],
    ]).get(i.relation) || clean(i.relation);
  return cap(subject) + " · " + relation + (i.context ? " · " + i.context : "");
};
const advice = (i) =>
  i.status === "Untested"
    ? "Collect a successful test run for this case before drawing a conclusion."
    : i.state === "Fixed"
      ? "Keep this case in the regression suite and verify that the policy remains current."
      : i.expected === "deny"
        ? "Check the server-side authorization rule for this action and record relationship. Require an explicit grant and rerun each affected role."
        : "Check the role mapping against the approved policy. Verify legitimate access without expanding permissions for other roles.";
const impact = (i) =>
  i.state === "Fixed"
    ? "Passed on retest"
    : i.status === "Untested"
      ? "No conclusive current result"
      : i.expected === "deny"
        ? "Unexpected access"
        : "Expected access denied";
const tag = (s) => '<span class="tag ' + esc(s) + '">' + esc(s) + "</span>";
const state = (s) => '<i class="dot ' + esc(s) + '"></i>' + esc(s);
const entries = (i) => i.indexes.map((idx) => cases[idx]);
const facts = (pairs) =>
  '<div class="grid">' +
  pairs
    .map(
      ([k, v]) =>
        '<div><div class="small">' +
        esc(k) +
        "</div><b>" +
        esc(v) +
        "</b></div>",
    )
    .join("") +
  "</div>";
const reviews = ["Pending", "Reviewed", "Needs follow-up"];
let page = 0,
  tab = "Findings",
  dirty = false,
  timer;
const perPage = 12;
function notify(message) {
  $("toast").textContent = message;
  $("toast").className = "show";
  clearTimeout(timer);
  timer = setTimeout(() => ($("toast").className = ""), 3600);
}
function overview() {
  document.title = "Tracefold · " + scope.project;
  $("project").textContent = scope.project;
  $("meta").textContent =
    (scope.demo ? "Demo  /  " : "") + "Access review  /  " + scope.assessed_on;
  $("foot").textContent = "Build " + scope.build + " · " + scope.assessor;
  const byRole = new Map();
  cases.forEach((c) => {
    if (!byRole.has(c.role)) byRole.set(c.role, []);
    byRole.get(c.role).push(c);
  });
  const roles = [...byRole.keys()].sort();
  const longest = Math.max(...roles.map((r) => byRole.get(r).length));
  const modest = longest <= 64 && roles.length <= 8;
  const lines = modest
    ? roles
        .map((r, n) => {
          const list = byRole.get(r);
          const failures = list.filter((c) => c.status === "Fail").length;
          const incomplete = list.filter((c) => c.status === "Untested").length;
          return `<button class="roleline" data-role="${n}" title="View tests for ${esc(r)}"><span>${esc(r)}</span>
    <span class="cells" style="--cols:${longest}" aria-hidden="true">${list.map((c) => '<i class="' + c.status + '"></i>').join("")}</span>
    <span>${list.length - failures - incomplete}/${list.length}</span></button>`;
        })
        .join("")
    : "<p>" +
      roles.length +
      " roles across " +
      scope.assets.length +
      " assets</p>";
  $("summary").innerHTML = `<div class="verdict">
      <div class="small">Build ${esc(scope.build)}</div>
      <strong>${active.length} open ${active.length === 1 ? "finding" : "findings"}</strong>
      <p>${db.baseline ? regressions + " regressed &nbsp; / &nbsp; " + fixed + " fixed &nbsp; / &nbsp; " : ""}${untested} unverified ${untested === 1 ? "case" : "cases"}</p>
      <p class="metrics">${rate === "—" ? "No completed tests" : rate + " pass rate"} &nbsp; · &nbsp; ${(((total - untested) * 100) / total).toFixed(1)}% coverage</p>
    </div>
    <div class="plot"><div class="row"><span class="small">${total} test cases</span>
      <div class="legend">${[
        ["Pass", passed, "passed"],
        ["Fail", failed, "failed"],
        ["Untested", untested, "unknown"],
      ]
        .map(
          ([key, count, label]) =>
            `<button data-status="${key}"><i class="${key}"></i>${count} ${label}</button>`,
        )
        .join("")}</div>
    </div>${lines}</div>`;
  document.querySelectorAll("[data-role]").forEach(
    (btn) =>
      (btn.onclick = () => {
        show("Test matrix");
        $("role").value = roles[Number(btn.dataset.role)];
        draw();
        $("role").focus();
      }),
  );
  document.querySelectorAll("[data-status]").forEach(
    (btn) =>
      (btn.onclick = () => {
        show("Test matrix");
        $("status").value = btn.dataset.status;
        draw();
        $("status").focus();
      }),
  );
}
function options(values) {
  return values.map((s) => "<option>" + esc(s) + "</option>").join("");
}
const hasContext = !!db.attributePolicy;
if (db.history?.length)
  document.querySelector('[data-tab="History"]').hidden = false;
function historyView() {
  $("panel").innerHTML =
    `<div class="tool"><h2>Assessment history</h2><span class="small">Same project and policy · latest 20 through run #${esc(db.runId)}</span></div>
    <div class="scroll"><table><thead><tr><th>Run</th><th>Build</th><th>Stored (UTC)</th><th>Decisions</th><th>Passed</th><th>Failed</th><th>Unknown</th></tr></thead><tbody>
    ${db.history
      .map(
        (
          r,
        ) => `<tr class="${r.id === db.runId ? "currentRun" : ""}"><td class="mono">#${esc(r.id)}</td><td>${esc(r.build)}</td><td>${esc(r.created)}</td>
       <td><div class="outcomes" aria-hidden="true">${["passed", "failed", "unknown"].map((k) => '<i class="' + k + '" style="flex:' + Number(r[k]) + '"></i>').join("")}</div></td><td>${esc(r.passed)}</td><td>${esc(r.failed)}</td><td>${esc(r.unknown)}</td></tr>`,
      )
      .join("")}</tbody></table></div>
    <p class="section">This report includes summary counts only for earlier runs. Use the run number with <code>--restore</code> and the original database to export a full assessment.</p>`;
}
function ruleTrace(c) {
  if (!c.context) return "";
  return `<div class="trace"><div class="small">Context / ${esc(c.context)}</div><code>${esc(c.attributes)}</code><div class="path">Role <b>${esc(c.baseDecision)}</b> → Expected <b>${esc(c.expected)}</b> → Observed <b>${esc(c.observed)}</b></div><code>Matching restrictions · ${esc(c.guards)}</code></div>`;
}
function show(view) {
  tab = view;
  page = 0;
  document.querySelectorAll("[data-tab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
    b.setAttribute("aria-current", b.dataset.tab === tab ? "page" : "false");
  });
  if (view === "History") return historyView();
  if (view === "Scope") return scopeView();
  if (view === "Report") return report();
  const matrix = tab === "Test matrix";
  $("panel").innerHTML =
    `<div class="tool"><h2>${tab} <span class="count" id="count"></span></h2>
  <div class="filters"><input id="q" type="search" aria-label="Search" placeholder="Search role, asset, evidence…">
  ${matrix ? '<select id="role" aria-label="Role">' + options(["All roles", ...new Set(cases.map((c) => c.role))]) + "</select>" : ""}
  ${matrix && hasContext ? '<select id="context" aria-label="Context">' + options(["All contexts", ...Object.keys(db.attributePolicy.contexts)]) + "</select>" : ""}
  <select id="severity" aria-label="Severity">${options(["All severities", ...severity])}</select>
  <select id="status" aria-label="Result">${options(matrix ? ["All results", "Pass", "Fail", "Untested"] : ["All states", "Open", "Persistent", "Regression", "First seen", "Unverified", "Fixed"])}</select></div></div>
  <div class="card"><div class="scroll" id="list"></div><div class="pager" id="pager"></div></div>`;
  for (const id of matrix
    ? ["q", "severity", "status", "role", ...(hasContext ? ["context"] : [])]
    : ["q", "severity", "status"])
    $(id).oninput = () => {
      page = 0;
      draw();
    };
  draw();
}
function draw() {
  const matrix = tab === "Test matrix";
  const term = $("q").value.toLowerCase().trim();
  const status = $("status").value,
    sev = $("severity").value;
  const rows = (matrix ? cases : issues).filter((i) => {
    if (
      matrix &&
      hasContext &&
      $("context").selectedIndex &&
      i.context !== $("context").value
    )
      return false;
    if (matrix && $("role").selectedIndex && $("role").value !== i.role)
      return false;
    if ($("severity").selectedIndex && sev !== i.severity) return false;
    if (
      $("status").selectedIndex &&
      !(matrix
        ? i.status === status
        : status === "Open"
          ? i.status === "Fail"
          : i.state === status)
    )
      return false;
    if (!term) return true;
    const details = matrix ? [i] : [i, ...entries(i)];
    return details.some((obj) =>
      Object.values(obj).join(" ").toLowerCase().includes(term),
    );
  });
  $("count").textContent = rows.length;
  const headings = matrix
    ? [
        "Asset",
        "Role",
        "Action",
        "Resource",
        "Relation",
        ...(hasContext ? ["Context", "Role grant", "Restrictions"] : []),
        "Policy",
        "Observed",
        "Result",
        "Evidence",
      ]
    : ["Reference", "Finding", "Severity", "Cases", "Retest", "Review", ""];
  page = Math.min(page, Math.max(0, Math.ceil(rows.length / perPage) - 1));
  const start = page * perPage;
  $("list").innerHTML = rows.length
    ? '<table class="' +
      (matrix ? "matrix" : "findings") +
      '"><thead><tr>' +
      headings.map((h) => "<th>" + h + "</th>").join("") +
      "</tr></thead><tbody>" +
      rows
        .slice(start, start + perPage)
        .map((i) =>
          matrix
            ? `<tr><td>${esc(i.asset)}</td><td>${esc(i.role)}</td><td>${esc(i.action)}</td><td>${esc(i.resource)}</td><td>${esc(i.relation)}</td>${hasContext ? `<td>${esc(i.context)}<small>${esc(i.attributes)}</small></td><td>${esc(i.baseDecision)}</td><td>${esc(i.guards)}</td>` : ""}<td>${esc(i.expected)}</td><td>${esc(i.observed)}</td><td>${tag(i.status)}</td><td class="mono">${esc(i.evidence || "—")}</td></tr>`
            : `<tr data-i="${issues.indexOf(i)}"><td class="mono">${esc(i.id)}</td>
      <td><button>${esc(title(i))}</button><small>${esc(i.asset)} &nbsp;·&nbsp; ${esc(impact(i))}</small></td>
      <td>${tag(i.severity)}</td><td>${i.indexes.length}</td><td>${state(i.state)}</td><td>${esc(i.review || "Pending")}</td><td class="arrow">›</td></tr>`,
        )
        .join("") +
      "</tbody></table>"
    : '<div class="empty">' +
      (!matrix && !issues.length
        ? "All recorded checks passed."
        : "No matches. Try clearing the filters.") +
      "</div>";
  $("pager").innerHTML =
    "<span>" +
    (rows.length ? start + 1 : 0) +
    "–" +
    Math.min(rows.length, start + perPage) +
    " of " +
    rows.length +
    '</span><div><button id="back">Previous</button><button id="next">Next</button></div>';
  $("back").disabled = page === 0;
  $("next").disabled = start + perPage >= rows.length;
  $("back").onclick = () => {
    page--;
    draw();
  };
  $("next").onclick = () => {
    page++;
    draw();
  };
  document
    .querySelectorAll("tr[data-i]")
    .forEach(
      (row) => (row.onclick = () => openFinding(issues[Number(row.dataset.i)])),
    );
}
function proof(i) {
  return entries(i)
    .map(
      (
        c,
      ) => `<div class="proof"><strong>${esc(c.role)} · expected ${esc(c.expected)}</strong>
    ${ruleTrace(c)}
    ${db.baseline ? "<code>Baseline &nbsp;" + esc(c.priorDecision) + " · " + esc(c.previous || "No evidence") + "</code>" : ""}
    <code>Current &nbsp; ${esc(c.observed)} · ${esc(c.evidence || "No evidence")}</code><code>${esc(c.caseId)}</code></div>`,
    )
    .join("");
}
function openFinding(i) {
  const d = $("detail");
  d.innerHTML = `<div class="row"><div class="mono">${esc(i.id)} &nbsp; ${tag(i.severity)}</div><button id="close" aria-label="Close">×</button></div>
    <h2>${esc(title(i))}</h2><p>${esc(impact(i))} · ${state(i.state)}</p>
    ${facts([
      ["Asset", i.asset],
      ["Owner", i.owner],
      ["Relationship", i.relation],
      ["Expected", i.expected],
    ])}
    <div class="section"><h3>Decision evidence</h3>${proof(i)}</div>
    <div class="section"><h3>Recommended action</h3><p>${esc(advice(i))}</p></div>
    <div class="section"><label for="review" class="small">Review status</label>
    <select id="review">${options(reviews)}</select>
    <label for="memo" class="small">Analyst notes</label>
    <textarea id="memo" rows="4" maxlength="2000" placeholder="Record context, a ticket ID or a retest decision.">${esc(i.note)}</textarea>
    <button class="primary" id="apply">Apply review</button><p>Use Save review to download a copy with your notes.</p></div>`;
  $("review").value = i.review || "Pending";
  $("close").onclick = () => d.close();
  $("apply").onclick = () => {
    i.review = $("review").value;
    i.note = $("memo").value.trim();
    dirty = true;
    $("save").innerHTML = "Save review • <span>↓</span>";
    d.close();
    draw();
    notify("Review applied. Save a copy to keep your notes.");
  };
  d.showModal();
  d.scrollTop = 0;
}
function scopeView() {
  $("panel").innerHTML =
    `<div class="card pad"><h2>Assessment scope</h2>${facts([
      ["Authorization reference", scope.authorization],
      ["Assessor", scope.assessor],
      ["Assets", scope.assets.join(", ")],
      ["Build", scope.build],
      ["Roles", [...new Set(cases.map((c) => c.role))].join(", ")],
      ["Comparison", db.comparison],
      [
        "Policy type",
        hasContext ? "Role grants with attribute restrictions" : "Role grants",
      ],
      ["Policy fingerprint", db.policyId],
    ])}
  ${
    hasContext
      ? `<h3>Attribute restrictions</h3>${Object.entries(
          db.attributePolicy.deny,
        )
          .map(
            ([name, match]) =>
              `<div class="trace"><strong>${esc(name)}</strong><code>Deny when ${esc(
                Object.entries(match)
                  .map(([k, v]) => k + " = " + v)
                  .join(" and "),
              )}</code></div>`,
          )
          .join("")}`
      : ""
  }
  <p>Only listed asset labels are accepted. The supplied authorization reference is recorded as provided. Tracefold cannot verify permission or the authenticity of the evidence.</p></div>
  <div class="card pad"><h3>How to read the results</h3><p>Each case compares a recorded decision against the same policy for a role, action, asset, resource and relationship. Missing records and errors count as unverified. Pass rate excludes them. Coverage includes all policy cases in its denominator.</p>
  <p>Open findings group failed cases across roles when their asset, action, resource, relationship, expected decision, severity, owner, context and retest state match. Severity comes from your policy. Review notes never override observed results.</p>
  <p>A regression passed previously. A persistent issue failed both times. A fixed case previously failed and now passes. First seen means there was no conclusive baseline.</p></div>`;
}
function report() {
  $("panel").innerHTML =
    `<article class="card pad"><h2>Access control assessment</h2>
  ${facts([
    ["Prepared by", scope.assessor],
    ["Authorization", scope.authorization],
    ["Assets", scope.assets.join(", ")],
    ["Build", scope.build],
  ])}
  <h3>Executive summary</h3>
  <p>${passed} of ${total} policy cases passed. Failed cases total ${failed}, grouped into ${active.length} open findings. Unverified cases total ${untested}. ${db.baseline ? "Retesting showed " + fixed + " fixes and " + regressions + " regressions." : "No baseline was supplied."}</p>
  <p>${severity.map((s, k) => s + " " + grouped[k]).join(" · ")} (open findings)</p>
  ${
    db.modelDraft
      ? `<section class="section"><h3>Model-generated draft</h3>
  <div class="mono" style="overflow-wrap:anywhere">${esc(db.modelDraft.model)}</div>
  <p class="memo" dir="auto" style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(db.modelDraft.text)}</p></section>`
      : ""
  }
  <h3 class="section">Method and limitations</h3>
  <p>Offline comparison of recorded authorization decisions against a supplied policy. Comparison mode: ${esc(db.comparison)}. Results cover only these cases. Priority reflects the supplied severity. A missing result or test error cannot verify a fix.</p>
  <h3 class="section">Finding register</h3>
  ${
    issues
      .map(
        (
          i,
        ) => `<section class="reportIssue"><span class="mono">${esc(i.id)} · ${esc(i.severity)} · ${esc(i.state)} · ${esc(i.review || "Pending")}</span>
  <h3>${esc(title(i))}</h3><p>${esc(impact(i))} · ${esc(i.asset)} · Owner ${esc(i.owner)}</p>
  ${proof(i)}<p>${esc(advice(i))}</p>${i.note ? '<p class="memo">Analyst note — ' + esc(i.note) + "</p>" : ""}</section>`,
      )
      .join("") || "<p>No exceptions recorded.</p>"
  }</article>`;
}
function saveReview() {
  const clone = document.documentElement.cloneNode(true);
  clone
    .querySelectorAll("[data-studio]")
    .forEach((element) => element.remove());
  const policy = clone.querySelector(
    'meta[http-equiv="Content-Security-Policy"]',
  );
  policy.content = policy.content.replace(
    /connect-src [^;]+/,
    "connect-src 'none'",
  );
  clone.querySelector("#data").textContent = JSON.stringify(db).replace(
    /</g,
    "\\u003c",
  );
  for (const id of [
    "panel",
    "detail",
    "summary",
    "toast",
    "foot",
    "project",
    "meta",
  ])
    clone.querySelector("#" + id).replaceChildren();
  clone.querySelector("#save").innerHTML = "Save review <span>↓</span>";
  clone.querySelector("#toast").className = "";
  const link = document.createElement("a");
  const url = URL.createObjectURL(
    new Blob(["<!doctype html>\n", clone.outerHTML], {
      type: "text/html;charset=utf-8",
    }),
  );
  link.href = url;
  link.download = "Tracefold-review.html";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
  dirty = false;
  $("save").innerHTML = "Save review <span>↓</span>";
  notify("Review snapshot prepared. Check your downloads.");
}
window.addEventListener("beforeunload", (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});
document
  .querySelectorAll("[data-tab]")
  .forEach((button) => (button.onclick = () => show(button.dataset.tab)));
$("save").onclick = saveReview;
let lastTab;
window.addEventListener("beforeprint", () => {
  if (tab !== "Report") {
    lastTab = tab;
    show("Report");
  }
});
window.addEventListener("afterprint", () => {
  if (lastTab) {
    show(lastTab);
    lastTab = null;
  }
});
$("print").onclick = () => {
  show("Report");
  window.print();
};
overview();
show("Findings");

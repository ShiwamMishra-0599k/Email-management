// The web page's behaviour. It asks the server for the sample emails, sends each
// one to be processed, and draws the results. All text is inserted as plain text
// (never as HTML), so an email can't inject code into the page.

const state = { emails: [], results: {}, selected: null, filter: "all", busy: false };
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

const displayName = (sender) => (sender.split("<")[0].trim().replace(/^"|"$/g, "") || sender);
const URGENCY = { high: "High", normal: "Normal", low: "Low" };

async function api(path, body) {
  const res = await fetch(path, body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {});
  if (!res.ok) throw new Error(`Server answered ${res.status}`);
  return res.json();
}

async function init() {
  try {
    const status = await api("/api/status");
    const mode = $("mode");
    mode.textContent = status.mode === "ai" ? `AI mode · ${status.model}` : "Offline demo mode (rules)";
    mode.className = `mode ${status.mode}`;
    mode.title = status.mode === "ai"
      ? "Google Gemini sorts the emails and writes the replies."
      : "No AI key is set, so simple keyword rules are used. Add GEMINI_API_KEY to switch on the AI.";
    $("agency").textContent = status.agency;
    const data = await api("/api/samples");
    state.emails = data.emails;
    render();
  } catch (e) {
    $("list").replaceChildren(el("li", { class: "row" }, "Could not load the inbox. Please refresh the page."));
  }
}

// ---------------------------------------------------------------- processing

async function processEmail(email) {
  state.results[email.id] = "loading";
  renderList();
  try {
    state.results[email.id] = await api("/api/process", { sender: email.sender, subject: email.subject, body: email.body });
  } catch (e) {
    state.results[email.id] = { error: "Something went wrong with this email. Please try again." };
  }
  render();
}

async function sortInbox() {
  if (state.busy) return;
  state.busy = true;
  $("sortBtn").disabled = true;
  $("sortBtn").textContent = "Sorting…";
  for (const email of state.emails) {
    if (!state.results[email.id] || state.results[email.id].error) await processEmail(email);
    if (!state.selected) select(email.id);
  }
  state.busy = false;
  $("sortBtn").disabled = false;
  $("sortBtn").textContent = "Sort the inbox";
}

// ---------------------------------------------------------------- rendering

function render() {
  renderStats();
  renderList();
  renderDetail();
}

function done() {
  return Object.values(state.results).filter((r) => r && r !== "loading" && !r.error);
}

function renderStats() {
  const rs = done();
  const n = (f) => (rs.length ? rs.filter(f).length : "–");
  $("statLeads").textContent = n((r) => r.category === "sales_lead");
  $("statHuman").textContent = n((r) => r.needs_human);
  $("statDrafts").textContent = n((r) => r.draft_reply);
  $("statSpam").textContent = n((r) => r.category === "spam");
  $("csvBtn").disabled = !rs.some((r) => r.category === "sales_lead");
}

function visible(email) {
  const r = state.results[email.id];
  if (state.filter === "all") return true;
  if (!r || r === "loading" || r.error) return false;
  if (state.filter === "human") return r.needs_human;
  return r.category === state.filter;
}

function chipsFor(r) {
  if (!r) return [el("span", { class: "pending" }, "Not sorted yet")];
  if (r === "loading") return [el("span", { class: "pending" }, el("span", { class: "spinner" }), "Working…")];
  if (r.error) return [el("span", { class: "chip spam" }, "Error")];
  return [
    el("span", { class: `chip ${r.category}` }, r.category_label),
    r.urgency === "high" && el("span", { class: "chip high" }, "Urgent"),
    r.needs_human && el("span", { class: "chip human" }, "Needs a person"),
  ];
}

function renderList() {
  const items = state.emails.filter(visible).map((email) =>
    el("li", {},
      el("button", {
        class: `row${state.selected === email.id ? " selected" : ""}`,
        onclick: () => { select(email.id); if (innerWidth <= 860) $("detail").scrollIntoView({ behavior: "smooth" }); },
        "aria-current": state.selected === email.id ? "true" : false,
      },
        el("div", { class: "row-top" },
          el("span", { class: "row-from" }, displayName(email.sender)),
          el("span", { class: "row-time" }, email.received || "")),
        el("div", { class: "row-subject" }, email.subject),
        el("div", { class: "chips" }, chipsFor(state.results[email.id])))));
  $("list").replaceChildren(...(items.length ? items : [el("li", { class: "row pending" }, "No emails here yet.")]));
}

function select(id) {
  state.selected = id;
  renderList();
  renderDetail();
}

function renderDetail() {
  const email = state.emails.find((e) => e.id === state.selected);
  if (!email) return;
  const r = state.results[email.id];
  const header = [
    el("h2", {}, email.subject),
    el("p", { class: "meta" }, `From ${email.sender}`),
    el("details", { class: "original" }, el("summary", {}, "Show the original email"), el("pre", {}, email.body)),
  ];

  if (!r || r.error) {
    $("detail").replaceChildren(...header,
      r?.error ? el("div", { class: "alert danger" }, r.error) : null,
      el("button", { class: "btn primary", onclick: () => processEmail(email) }, "Run the helper on this email"));
    return;
  }
  if (r === "loading") {
    $("detail").replaceChildren(...header, el("p", { class: "pending" }, el("span", { class: "spinner" }), "The helper is reading this email…"));
    return;
  }

  const pct = Math.round(r.confidence * 100);
  const parts = [
    ...header,
    el("div", { class: "section-title" }, "What the helper decided"),
    el("div", { class: "decision" },
      el("div", { class: "box" }, el("div", { class: "k" }, "Category"), el("div", { class: "v" }, r.category_label)),
      el("div", { class: "box" }, el("div", { class: "k" }, "Urgency"), el("div", { class: "v" }, URGENCY[r.urgency])),
      el("div", { class: "box" }, el("div", { class: "k" }, "How sure"), el("div", { class: "v" }, `${pct}%`),
        el("div", { class: "bar" }, el("span", { style: `width:${pct}%` })))),
    el("p", { class: "reason" }, el("strong", {}, "Why: "), r.reason),
  ];

  if (r.safety_flags.length) {
    parts.push(el("div", { class: "alert danger", role: "alert" },
      el("strong", {}, "Safety check found warning signs"), el("ul", {}, r.safety_flags.map((f) => el("li", {}, f)))));
  }

  if (r.lead) {
    const rows = [["Contact", r.lead.contact_name], ["Company", r.lead.company], ["Wants", r.lead.service_wanted],
      ["Budget", r.lead.budget], ["Timeline", r.lead.timeline]];
    parts.push(el("div", { class: "section-title" }, "Lead details"),
      el("table", { class: "lead" }, el("tbody", {}, rows.map(([k, v]) =>
        el("tr", {}, el("th", { scope: "row" }, k), el("td", { class: v ? "" : "missing" }, v || "Not mentioned"))))));
  }

  parts.push(el("div", { class: "section-title" }, "Steps the helper took"),
    el("ol", { class: "steps" }, r.steps.map((s) => el("li", { class: s.status }, el("b", {}, s.name), el("span", {}, ` · ${s.detail}`)))));

  if (r.needs_human) {
    parts.push(el("div", { class: "alert warn" }, el("strong", {}, "A person should look at this"),
      el("ul", {}, r.review_notes.map((n) => el("li", {}, n)))));
  }

  if (r.draft_reply) {
    const box = el("textarea", { class: "draft", "aria-label": "Draft reply" });
    box.value = r.draft_reply;
    const copied = el("span", { class: "note", "aria-live": "polite" });
    parts.push(el("div", { class: "section-title" }, "Draft reply (you can edit it)"), box,
      el("div", { class: "draft-actions" },
        el("button", { class: "btn small primary", onclick: async () => {
          try { await navigator.clipboard.writeText(box.value); copied.textContent = "Copied!"; }
          catch { box.select(); copied.textContent = "Press Ctrl+C to copy"; }
        } }, "Copy reply"),
        el("span", { class: "note" }, "Nothing is sent automatically. A person reviews every reply."), copied));
  } else {
    parts.push(el("div", { class: "section-title" }, "Draft reply"), el("p", { class: "note" }, "No reply drafted: this email is spam or a scam."));
  }
  $("detail").replaceChildren(...parts);
}

// ---------------------------------------------------------------- leads CSV

function csvCell(value) {
  let v = String(value ?? "");
  if (/^[=+\-@\t\r]/.test(v)) v = "'" + v; // stop spreadsheet formulas
  return `"${v.replace(/"/g, '""')}"`;
}

function downloadLeads() {
  const header = ["Contact", "Company", "Email from", "Wants", "Budget", "Timeline", "Urgency", "Subject"];
  const lines = [header.map(csvCell).join(",")];
  for (const email of state.emails) {
    const r = state.results[email.id];
    if (!r || !r.lead) continue;
    lines.push([r.lead.contact_name, r.lead.company, email.sender, r.lead.service_wanted, r.lead.budget,
      r.lead.timeline, r.urgency, email.subject].map(csvCell).join(","));
  }
  const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
  const a = el("a", { href: URL.createObjectURL(blob), download: "new-leads.csv" });
  document.body.append(a);
  a.click();
  a.remove();
}

// ---------------------------------------------------------------- events

$("sortBtn").addEventListener("click", sortInbox);
$("csvBtn").addEventListener("click", downloadLeads);
$("ownBtn").addEventListener("click", () => $("ownDialog").showModal());
$("ownCancel").addEventListener("click", () => $("ownDialog").close());
$("ownForm").addEventListener("submit", (ev) => {
  const f = new FormData(ev.target);
  const body = String(f.get("body") || "").trim();
  if (!body) return;
  const email = {
    id: `own-${Date.now()}`,
    sender: String(f.get("sender") || "").trim() || "You (test email)",
    subject: String(f.get("subject") || "").trim() || "(no subject)",
    body,
    received: "Just now",
  };
  state.emails.unshift(email);
  ev.target.reset();
  state.filter = "all";
  document.querySelectorAll(".tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.filter === "all");
    t.setAttribute("aria-selected", t.dataset.filter === "all");
  });
  select(email.id);
  processEmail(email);
});
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
  state.filter = tab.dataset.filter;
  document.querySelectorAll(".tab").forEach((t) => {
    t.classList.toggle("active", t === tab);
    t.setAttribute("aria-selected", t === tab);
  });
  renderList();
}));

init();

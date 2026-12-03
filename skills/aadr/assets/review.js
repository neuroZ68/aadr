{
"use strict";
const BOOT = JSON.parse(document.getElementById("aadr-boot").textContent);
const LOCAL = BOOT.mode === "local";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const S = {
  lenses: BOOT.lenses || [], findings: BOOT.findings || [], comments: [], counts: BOOT.counts || null,
  round: BOOT.round || 0, v: "", docHash: "", tab: "findings", status: "open", hidden: new Set(), docHTML: null,
  composing: null, replyDrafts: {}, pendingLens: null,
};
const store = {
  get(k, d) { try { const v = localStorage.getItem("aadr:" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("aadr:" + k, JSON.stringify(v)); } catch (e) { /* storage may be blocked */ } },
};
const storeKey = (BOOT.document && BOOT.document.file) || "doc";
S.hidden = new Set(store.get(storeKey + ":hidden", []));
S.status = store.get(storeKey + ":status", "open");

const lensById = () => Object.fromEntries(S.lenses.map((l) => [l.id, l]));
const lensColor = (l) => (l && /^[A-Z]$/.test(l.prefix) && "GDVFSCTLRPOA".includes(l.prefix) ? `var(--l-${l.prefix})` : "var(--l-X)");

/* ---------- text normalisation shared with aadr_core.norm ---------- */
const PUNCT = { "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'", "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"', "–": "-", "—": "-", "‒": "-", "―": "-", "−": "-", " ": " ", " ": " ", " ": " " };
function normStr(s) {
  return String(s || "").normalize("NFC").replace(/[‘’‚‛′“”„‟″–—‒―−   ]/g, (c) => PUNCT[c]).replace(/​/g, "").replace(/…/g, "...").replace(/\s+/g, " ").trim();
}
function looseStr(s) {
  return normStr(s).replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[*_`]/g, "").replace(/\s+/g, " ").trim().toLowerCase();
}
function skipNode(n) { const p = n.parentElement; return !p || p.closest(".ftag, .aadr-fnback, script, style"); }

/* Build the normalised text of #doc with a map back to (node, offset). */
function textMap(root, loose) {
  const nodes = [], chars = [], map = [];
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let space = true;
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    if (skipNode(n)) continue;
    const ni = nodes.push(n) - 1, t = n.data;
    for (let i = 0; i < t.length; i++) {
      let c = t[i];
      if (PUNCT[c] !== undefined) c = PUNCT[c];
      if (c === "​") continue;
      if (loose && (c === "*" || c === "_" || c === "`")) continue;
      if (/\s/.test(c)) { if (space) continue; c = " "; space = true; } else space = false;
      if (c === "…") { for (const d of "...") { chars.push(d); map.push([ni, i]); } continue; }
      if (loose) { const l = c.toLowerCase(); if (l.length === 1) c = l; }
      chars.push(c); map.push([ni, i]);
    }
  }
  return { nodes, text: chars.join(""), map };
}
function findRange(tm, q, occurrence) {
  if (!q) return null;
  let from = 0, idx = -1;
  for (let k = 0; k < Math.max(1, occurrence || 1); k++) {
    idx = tm.text.indexOf(q, from);
    if (idx < 0) return k === 0 ? null : findRange(tm, q, 1);
    from = idx + 1;
  }
  const a = tm.map[idx], b = tm.map[idx + q.length - 1];
  return { sn: tm.nodes[a[0]], so: a[1], en: tm.nodes[b[0]], eo: b[1] + 1 };
}
function locate(quote, occurrence) {
  const doc = $("doc");
  let r = findRange(textMap(doc, false), normStr(quote), occurrence);
  if (!r) r = findRange(textMap(doc, true), looseStr(quote), occurrence);
  return r;
}

/* Wrap a located range in <mark> elements (one per text node it crosses). */
function wrapRange(r, make) {
  const doc = $("doc");
  const w = document.createTreeWalker(doc, NodeFilter.SHOW_TEXT);
  const segs = [];
  let on = false;
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    if (n === r.sn) on = true;
    if (on && !skipNode(n)) {
      const s = n === r.sn ? r.so : 0, e = n === r.en ? r.eo : n.data.length;
      if (e > s && n.data.slice(s, e).trim()) segs.push([n, s, e]);
    }
    if (n === r.en) break;
  }
  const marks = [];
  for (const [n, s, e] of segs) {
    let node = n;
    if (s > 0) node = node.splitText(s);
    if (e - s < node.data.length) node.splitText(e - s);
    const m = make();
    node.parentNode.insertBefore(m, node);
    m.appendChild(node);
    marks.push(m);
  }
  return marks;
}

/* ---------- the document ---------- */
function setDoc(html) {
  if (html != null) S.docHTML = html;
  const doc = $("doc");
  if (S.docHTML != null) doc.innerHTML = S.docHTML;
  else S.docHTML = doc.innerHTML;
  anchor();
}
function anchor() {
  const doc = $("doc");
  if (S.docHTML != null) doc.innerHTML = S.docHTML;
  const h1 = doc.firstElementChild;
  if (h1 && h1.tagName === "H1" && normStr(h1.textContent) === normStr($("doc-title").textContent)) h1.hidden = true;
  const lm = lensById();
  const located = {};
  const order = [];
  for (const f of S.findings) {
    if (!f.quote) continue;
    const r = locate(f.quote, f.occurrence);
    if (!r) continue;
    const l = lm[f.lens];
    const marks = wrapRange(r, () => {
      const m = document.createElement("mark");
      m.className = "f";
      m.dataset.f = f.id;
      m.style.setProperty("--lc", lensColor(l));
      return m;
    });
    if (!marks.length) continue;
    const tag = document.createElement("span");
    tag.className = "ftag";
    tag.dataset.f = f.id;
    tag.textContent = f.id;
    tag.style.setProperty("--lc", lensColor(l));
    marks[marks.length - 1].after(tag);
    marks[0].tabIndex = 0;
    marks[0].setAttribute("role", "button");
    marks[0].setAttribute("aria-label", `Finding ${f.id}`);
    located[f.id] = marks;
  }
  if (LOCAL) {
    for (const c of S.comments) {
      if (!c.quote || c.kind !== "comment") continue;
      const r = locate(c.quote, c.occurrence);
      if (!r) continue;
      wrapRange(r, () => {
        const m = document.createElement("mark");
        m.className = "cm" + (c.status === "resolved" ? " done" : "");
        m.dataset.c = c.id;
        return m;
      });
    }
  }
  for (const m of doc.querySelectorAll("mark.f")) order.push(m.dataset.f);
  S.located = located;
  S.order = [...new Set(order)];
  applyVisibility();
}
function visible(f) {
  const l = lensById()[f.lens];
  if (S.hidden.has(f.lens) || (l && !l.on)) return false;
  if (S.status === "open") return f.status === "open";
  if (S.status === "closed") return f.status !== "open";
  return true;
}
function applyVisibility() {
  const byId = Object.fromEntries(S.findings.map((f) => [f.id, f]));
  for (const el of $("doc").querySelectorAll("mark.f, .ftag")) {
    const f = byId[el.dataset.f];
    el.classList.toggle("hide", !f || !visible(f));
  }
}

/* ---------- masthead ---------- */
function counts() {
  if (S.counts && !LOCAL) return S.counts;
  const c = { open: 0, fixed: 0, kept: 0, withdrawn: 0, by_lens: {} };
  for (const f of S.findings) {
    c[f.status] = (c[f.status] || 0) + 1;
    const d = (c.by_lens[f.lens] = c.by_lens[f.lens] || { open: 0 });
    d[f.status] = (d[f.status] || 0) + 1;
  }
  return c;
}
function renderMast() {
  const c = counts(), lm = lensById();
  $("round").textContent = S.round ? `round ${S.round}` : "first pass";
  const total = S.findings.length;
  const segs = S.lenses.filter((l) => (c.by_lens[l.id] || {}).open).map((l) =>
    `<i style="width:${(100 * c.by_lens[l.id].open) / Math.max(1, c.open)}%;background:${lensColor(l)}" title="${esc(l.name)}: ${c.by_lens[l.id].open} open"></i>`).join("");
  $("progress").innerHTML = total
    ? `<span class="big">${c.open}<small>open</small></span>
       <span class="stats">${total} found &middot; ${c.fixed || 0} fixed &middot; ${c.kept || 0} kept${c.withdrawn ? ` &middot; ${c.withdrawn} withdrawn` : ""}</span>
       ${c.open ? `<span class="bar" role="img" aria-label="Open findings by lens">${segs}</span>` : ""}`
    : `<span class="stats">No findings yet.${LOCAL ? " Your agent adds them as it reads." : ""}</span>`;
  void lm;
  if (LOCAL) {
    const sent = S.comments.filter((x) => x.status === "sent").length;
    const a = $("agent");
    a.hidden = false;
    a.className = "agent" + (sent ? " busy" : "");
    a.innerHTML = sent
      ? `<span class="dot"></span>${sent} sent to your agent. If nothing happens in a minute, tell it: &ldquo;check comments&rdquo;.`
      : `<span class="dot"></span>Select any text to comment. Comments go to your agent when you send them.`;
  }
}

/* ---------- findings panel ---------- */
function renderChips() {
  const c = counts();
  $("chips").innerHTML = S.lenses.filter((l) => l.on).map((l) => {
    const n = (c.by_lens[l.id] || {}).open || 0;
    return `<button class="chip" data-lens="${esc(l.id)}" aria-pressed="${!S.hidden.has(l.id)}" style="--lc:${lensColor(l)}" title="${esc(l.short)}"><b>${n}</b>${esc(l.name)}</button>`;
  }).join("");
  for (const b of $("statusf").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.s === S.status));
}
function findingCard(f) {
  const l = lensById()[f.lens] || { name: f.lens, prefix: "?" };
  const closed = f.status !== "open";
  const sev = f.severity === "high" ? `<span class="pill high">high</span>` : "";
  const st = closed ? `<span class="pill ${f.status === "fixed" ? "fixed" : ""}">${esc(f.status)}</span>` : "";
  const verdict = f.verdict ? `<span class="pill">${esc(f.verdict)}</span>` : "";
  const located = S.located && S.located[f.id];
  const quote = f.quote
    ? `<p class="q${located ? "" : " none"}" data-go="${esc(f.id)}">${located ? "" : "Not found in the current text: "}&ldquo;${esc(f.quote.length > 220 ? f.quote.slice(0, 219) + "…" : f.quote)}&rdquo;</p>`
    : `<p class="q none">Applies to ${f.section ? esc(f.section) : "the whole document"}</p>`;
  const sug = f.suggestion ? `<p class="sug"><b>Suggestion</b>${esc(f.suggestion)}</p>` : "";
  const who = f.for ? `<p class="src">For: ${esc(f.for)}</p>` : "";
  const src = (f.sources || []).length ? `<p class="src">Checked: ${f.sources.map((s) => /^https?:\/\//.test(s) ? `<a href="${esc(s)}" target="_blank" rel="noopener noreferrer">${esc(s)}</a>` : esc(s)).join("; ")}</p>` : "";
  const res = closed && f.resolution ? `<p class="src">${esc(f.resolution)}</p>` : "";
  let actions = "";
  if (LOCAL) {
    actions = closed
      ? `<div class="row"><button class="btn quiet" data-act="reopen" data-f="${esc(f.id)}">Reopen</button></div>`
      : `<div class="row"><button class="btn primary" data-act="fix" data-f="${esc(f.id)}">Fix</button><button class="btn" data-act="discuss" data-f="${esc(f.id)}">Discuss</button><button class="btn quiet" data-act="keep" data-f="${esc(f.id)}">Keep as is</button></div>`;
  }
  return `<article class="card${closed ? " closed" : ""}" id="card-${esc(f.id)}" style="--lc:${lensColor(l)}">
    <h3><span class="id">${esc(f.id)}</span>${esc(l.name)}${f.section ? ` &middot; ${esc(f.section)}` : ""} ${sev}${verdict}${st}</h3>
    ${quote}<p>${esc(f.note)}</p>${sug}${who}${src}${res}${actions}</article>`;
}
function renderFindings() {
  renderChips();
  const pos = Object.fromEntries((S.order || []).map((id, i) => [id, i]));
  const list = S.findings.filter(visible).sort((a, b) => (pos[a.id] ?? 1e9) - (pos[b.id] ?? 1e9) || a.created.localeCompare(b.created));
  const open = S.findings.filter((f) => f.status === "open").length;
  $("n-findings").textContent = open;
  $("findings").innerHTML = list.length ? list.map(findingCard).join("")
    : `<p class="empty">${S.findings.length ? "Nothing here with these filters." : "No findings yet."}</p>`;
  $("panel-toggle").textContent = `${open} open finding${open === 1 ? "" : "s"}`;
  $("howto").innerHTML = LOCAL ? ""
    : "Select text in the document, write a comment, and choose <b>Send to Claude</b>. To act on a finding, comment on its highlight: &ldquo;fix&rdquo;, &ldquo;keep as is&rdquo;, or your question.";
}

/* ---------- comments panel (local) ---------- */
const STATUS_WORD = { draft: "Draft", sent: "Sent, waiting for the agent", answered: "Answered", resolved: "Resolved" };
function commentCard(c) {
  const msgs = c.thread.map((m) => `<p class="msg${m.by === "agent" ? " by-agent" : ""}"><span class="who">${m.by === "agent" ? "Agent" : "You"}</span>${esc(m.text)}</p>`).join("");
  const q = c.quote ? `<p class="q" data-goc="${esc(c.id)}">&ldquo;${esc(c.quote.length > 200 ? c.quote.slice(0, 199) + "…" : c.quote)}&rdquo;</p>` : "";
  let actions = "";
  if (c.status === "draft") actions = `<div class="row"><button class="btn primary" data-cact="send" data-c="${c.id}">Send to agent</button><button class="btn quiet" data-cact="delete" data-c="${c.id}">Delete</button></div>`;
  else if (c.status === "answered") actions = `<label class="sr" for="r-${c.id}">Reply</label><textarea id="r-${c.id}" rows="2" data-reply="${c.id}" placeholder="Reply">${esc(S.replyDrafts[c.id] || "")}</textarea>
    <div class="row"><button class="btn primary" data-cact="reply" data-c="${c.id}">Reply and send</button><button class="btn" data-cact="resolve" data-c="${c.id}">Resolve</button></div>`;
  else if (c.status === "resolved") actions = `<div class="row"><button class="btn quiet" data-cact="reopen" data-c="${c.id}">Reopen</button></div>`;
  const kind = c.kind === "fix" ? `Fix ${esc(c.finding)}` : c.kind === "scan" ? "Re-review" : esc(c.id);
  return `<article class="card${c.status === "resolved" ? " closed" : ""}" id="cc-${c.id}">
    <h3><span class="id">${kind}</span>${c.section ? esc(c.section) + " " : ""}<span class="pill ${c.status}">${STATUS_WORD[c.status]}</span></h3>${q}${msgs}${actions}</article>`;
}
function renderComments() {
  if (!LOCAL) return;
  const rank = { sent: 0, answered: 1, draft: 2, resolved: 3 };
  const list = [...S.comments].sort((a, b) => rank[a.status] - rank[b.status] || b.created.localeCompare(a.created));
  const active = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.reply : null;
  $("comments").innerHTML = list.length ? list.map(commentCard).join("") : `<p class="empty">No comments yet. Select text in the document to start one.</p>`;
  if (active && $("r-" + active)) { const t = $("r-" + active); t.focus(); t.selectionStart = t.selectionEnd = t.value.length; }
  const drafts = S.comments.filter((c) => c.status === "draft").length;
  $("sendall-row").hidden = drafts < 2;
  $("sendall").textContent = `Send ${drafts} drafts to agent`;
  const open = S.comments.filter((c) => c.status !== "resolved").length;
  $("n-comments").textContent = open || "";
}

/* ---------- lenses panel ---------- */
function renderLenses() {
  $("lens-hint").innerHTML = LOCAL
    ? "Switch a lens off to stop it in the next review and hide its findings. Switch one on, then ask for a re-review."
    : "These lenses ran for this review. To change them, comment &ldquo;turn on fact check&rdquo; (or off) and send it to Claude. The chips on the Findings tab only hide findings on this page.";
  $("lenses").innerHTML = S.lenses.map((l) => `<div class="lens" style="--lc:${lensColor(l)}">
    <button class="sw" role="switch" aria-checked="${l.on}" aria-label="${esc(l.name)}" data-lsw="${esc(l.id)}" ${LOCAL ? "" : "disabled"}></button>
    <div><h4><span>${esc(l.prefix)}</span>${esc(l.name)}${l.custom ? " (custom)" : ""}</h4><p>${esc(l.short)}</p></div></div>`).join("");
  $("rescan-row").hidden = !LOCAL || !S.pendingLens;
}

/* ---------- interaction ---------- */
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("on");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove("on"), 2600);
}
function setTab(name) {
  S.tab = name;
  for (const b of document.querySelectorAll(".tabs button")) b.setAttribute("aria-selected", String(b.dataset.tab === name));
  for (const p of ["findings", "comments", "lenses"]) $("p-" + p).hidden = p !== name;
}
function openPanel() {
  const p = $("panel");
  if (!p.classList.contains("open")) { p.classList.add("open"); $("panel-toggle").setAttribute("aria-expanded", "true"); }
}
function goToFinding(id, fromDoc) {
  const f = S.findings.find((x) => x.id === id);
  if (!f) return;
  if (fromDoc) {
    if (!visible(f)) { S.status = "all"; S.hidden.delete(f.lens); renderFindings(); applyVisibility(); }
    setTab("findings"); openPanel();
    const card = $("card-" + id);
    if (card) { card.scrollIntoView({ block: "nearest", behavior: "smooth" }); card.classList.remove("flash"); void card.offsetWidth; card.classList.add("flash"); }
  } else {
    const marks = S.located && S.located[id];
    if (!marks) return;
    marks[0].scrollIntoView({ block: "center", behavior: "smooth" });
    for (const m of marks) { m.classList.remove("flash"); void m.offsetWidth; m.classList.add("flash"); }
  }
}

async function api(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-AADR-Token": BOOT.token }, body: JSON.stringify(body || {}) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
async function act(path, body, msg) {
  try { await api(path, body); if (msg) toast(msg); await poll(true); }
  catch (e) { toast("Could not save: " + e.message); }
}

document.addEventListener("click", (e) => {
  const t = e.target.closest("button, mark, .ftag, [data-go], [data-goc]");
  if (!t) return;
  if (t.matches(".tabs button")) return setTab(t.dataset.tab);
  if (t.id === "panel-toggle") { const p = $("panel"); const o = p.classList.toggle("open"); t.setAttribute("aria-expanded", String(o)); return; }
  if (t.matches(".chip")) {
    const id = t.dataset.lens;
    S.hidden.has(id) ? S.hidden.delete(id) : S.hidden.add(id);
    store.set(storeKey + ":hidden", [...S.hidden]);
    renderFindings(); applyVisibility(); return;
  }
  if (t.matches("#statusf button")) { S.status = t.dataset.s; store.set(storeKey + ":status", S.status); renderFindings(); applyVisibility(); return; }
  if (t.matches("mark.f, .ftag")) { if (!t.classList.contains("hide") && !String(window.getSelection())) goToFinding(t.dataset.f, true); return; }
  if (t.matches("mark.cm")) { if (!String(window.getSelection())) { setTab("comments"); openPanel(); const c = $("cc-" + t.dataset.c); if (c) c.scrollIntoView({ block: "nearest", behavior: "smooth" }); } return; }
  if (t.dataset.go) return goToFinding(t.dataset.go, false);
  if (t.dataset.goc) { const m = $("doc").querySelector(`mark.cm[data-c="${t.dataset.goc}"]`); if (m) m.scrollIntoView({ block: "center", behavior: "smooth" }); return; }
  if (!LOCAL) return;
  if (t.dataset.act) {
    const f = S.findings.find((x) => x.id === t.dataset.f);
    if (t.dataset.act === "fix") return act(`/api/finding/${f.id}/fix`, {}, `Sent: fix ${f.id}`);
    if (t.dataset.act === "keep") return act(`/api/finding/${f.id}/keep`, {}, `${f.id} kept as written`);
    if (t.dataset.act === "reopen") return act(`/api/finding/${f.id}/reopen`, {}, `${f.id} reopened`);
    if (t.dataset.act === "discuss") return compose({ quote: f.quote || "", section: f.section || "", occurrence: f.occurrence || 1, prefix: `About ${f.id}: ` });
  }
  if (t.dataset.cact) {
    const id = t.dataset.c;
    if (t.dataset.cact === "reply") {
      const text = ($("r-" + id) || {}).value || "";
      if (!text.trim()) return toast("Write a reply first");
      delete S.replyDrafts[id];
      return act(`/api/comment/${id}/reply`, { text }, "Sent to agent");
    }
    return act(`/api/comment/${id}/${t.dataset.cact}`, {}, { send: "Sent to agent", resolve: "Resolved", reopen: "Reopened", delete: "Draft deleted" }[t.dataset.cact]);
  }
  if (t.dataset.lsw) {
    const l = S.lenses.find((x) => x.id === t.dataset.lsw);
    const on = !l.on;
    l.on = on;
    S.pendingLens = true;
    renderLenses();
    return act("/api/lenses", on ? { on: [l.id] } : { off: [l.id] }, `${l.name} ${on ? "on" : "off"}`);
  }
  if (t.id === "rescan") { S.pendingLens = false; return act("/api/scan", {}, "Sent: re-review"); }
  if (t.id === "sendall") return act("/api/send-all", {}, "Drafts sent to agent");
  if (t.id === "c-draft") return submitComposer(false);
  if (t.id === "c-cancel") { closeComposer(); return; }
});
document.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches("mark.f")) { e.preventDefault(); goToFinding(e.target.dataset.f, true); }
  if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && e.target.id === "c-text") { e.preventDefault(); submitComposer(true); }
});
document.addEventListener("input", (e) => { if (e.target.dataset && e.target.dataset.reply) S.replyDrafts[e.target.dataset.reply] = e.target.value; });

/* selection -> comment (local) */
function selectionInfo() {
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
  const range = sel.getRangeAt(0);
  const doc = $("doc");
  if (!doc.contains(range.commonAncestorContainer)) return null;
  const frag = range.cloneContents();
  for (const x of frag.querySelectorAll(".ftag, .aadr-fnback")) x.remove();
  const quote = normStr(frag.textContent);
  if (quote.length < 2) return null;
  const pre = document.createRange();
  pre.setStart(doc, 0);
  pre.setEnd(range.startContainer, range.startOffset);
  const pf = pre.cloneContents();
  for (const x of pf.querySelectorAll(".ftag, .aadr-fnback")) x.remove();
  const before = normStr(pf.textContent).length;
  const tm = textMap(doc, false);
  let occ = 0, i = -1;
  while ((i = tm.text.indexOf(quote, i + 1)) >= 0 && i <= before + 1) occ++;
  let section = "";
  for (const h of doc.querySelectorAll("h1,h2,h3,h4,h5,h6")) {
    if (h.compareDocumentPosition(range.startContainer) & Node.DOCUMENT_POSITION_FOLLOWING || h.contains(range.startContainer)) section = h.textContent.trim();
  }
  return { quote: quote.slice(0, 2000), occurrence: Math.max(1, occ), section: section.slice(0, 200), rect: range.getBoundingClientRect() };
}
function placeSelButton() {
  const b = $("sel");
  const info = LOCAL ? selectionInfo() : null;
  if (!info) { b.hidden = true; return; }
  S.selInfo = info;
  b.hidden = false;
  const top = window.scrollY + info.rect.top - b.offsetHeight - 8;
  const left = Math.min(window.scrollX + info.rect.left, window.scrollX + document.documentElement.clientWidth - b.offsetWidth - 12);
  b.style.top = Math.max(window.scrollY + 4, top) + "px";
  b.style.left = Math.max(8, left) + "px";
}
document.addEventListener("selectionchange", () => { clearTimeout(placeSelButton.t); placeSelButton.t = setTimeout(placeSelButton, 120); });
$("sel").addEventListener("mousedown", (e) => e.preventDefault());
$("sel").addEventListener("click", () => { if (S.selInfo) compose(S.selInfo); $("sel").hidden = true; });

function compose(info) {
  S.composing = { quote: info.quote, occurrence: info.occurrence, section: info.section };
  setTab("comments"); openPanel();
  $("composer").hidden = false;
  $("c-quote").innerHTML = info.quote ? `&ldquo;${esc(info.quote.length > 240 ? info.quote.slice(0, 239) + "…" : info.quote)}&rdquo;${info.section ? ` <span class="src">&middot; ${esc(info.section)}</span>` : ""}` : "";
  const t = $("c-text");
  t.value = info.prefix || "";
  t.focus();
  $("composer").scrollIntoView({ block: "nearest" });
}
function closeComposer() { S.composing = null; $("composer").hidden = true; $("c-text").value = ""; }
async function submitComposer(send) {
  const text = $("c-text").value.trim();
  if (!text) { toast("Write a comment first"); return; }
  const c = S.composing || {};
  const body = { text, quote: c.quote || "", section: c.section || "", occurrence: c.occurrence || 1, send };
  closeComposer();
  window.getSelection().removeAllRanges();
  await act("/api/comment", body, send ? "Sent to agent" : "Draft saved");
}
$("composer").addEventListener("submit", (e) => { e.preventDefault(); submitComposer(true); });

/* ---------- live state (local) ---------- */
let polling = false;
async function poll(force) {
  if (!LOCAL || (polling && !force)) return;
  polling = true;
  try {
    const q = `?v=${force ? "" : encodeURIComponent(S.v)}&doc=${encodeURIComponent(S.docHash)}`;
    const r = await fetch("/api/state" + q, { headers: { "X-AADR-Token": BOOT.token } });
    if (!r.ok) throw new Error(r.status);
    const st = await r.json();
    if (st.unchanged) return;
    const first = !S.v;
    const before = Object.fromEntries(S.comments.map((c) => [c.id, c.thread.length]));
    S.v = st.v;
    S.findings = st.findings; S.lenses = st.lenses; S.counts = st.counts; S.round = st.round;
    S.comments = st.comments;
    const docChanged = st.document.html != null;
    if (docChanged) { S.docHash = st.document.hash; $("doc-title").textContent = st.document.title; }
    const y = window.scrollY;
    if (docChanged) setDoc(st.document.html); else anchor();
    if (!first) window.scrollTo(0, y);
    renderAll();
    if (!first) {
      if (docChanged) toast("The document was updated");
      for (const c of S.comments) {
        const last = c.thread[c.thread.length - 1];
        if (before[c.id] !== undefined && c.thread.length > before[c.id] && last.by === "agent") { toast(`Your agent answered ${c.kind === "fix" ? c.finding : c.id}`); break; }
      }
    }
    $("agent").dataset.offline = "";
  } catch (e) {
    const a = $("agent");
    a.hidden = false; a.className = "agent busy";
    a.innerHTML = `<span class="dot"></span>Lost the connection to the review server. Ask your agent to run <code>aadr.py serve</code> again.`;
  } finally { polling = false; }
}
function renderAll() { renderMast(); renderFindings(); renderComments(); renderLenses(); }

/* ---------- start ---------- */
const hashTab = { "#review-comments": "comments", "#review-lenses": "lenses" }[location.hash];
if (LOCAL) {
  $("t-comments").hidden = false;
  setDoc(null);
  renderAll();
  poll(true);
  setInterval(() => { if (!document.hidden) poll(false); }, 1500);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(false); });
} else {
  S.round = BOOT.round || 0;
  setDoc(null);
  renderAll();
}
if (hashTab && (LOCAL || hashTab !== "comments")) setTab(hashTab);
}

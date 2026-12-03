{
"use strict";
const BOOT = JSON.parse(document.getElementById("aadr-boot").textContent);
const LOCAL = BOOT.mode === "local";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const S = {
  lenses: BOOT.lenses || [], findings: BOOT.findings || [], comments: [], counts: BOOT.counts || null,
  round: BOOT.round || 0, v: "", docHash: "", tab: "findings", status: "open", hidden: new Set(), docHTML: null,
  composing: null, replyDrafts: {}, newDraft: "", pendingLens: null, pop: null, cAnchors: {},
};
const store = {
  get(k, d) { try { const v = localStorage.getItem("aadr:" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("aadr:" + k, JSON.stringify(v)); } catch (e) { /* storage may be blocked */ } },
};
const storeKey = (BOOT.document && BOOT.document.file) || "doc";
S.hidden = new Set(store.get(storeKey + ":hidden", []));
S.status = store.get(storeKey + ":status", "open");
S.showResolved = store.get(storeKey + ":showResolved", false);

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
  S.cAnchors = {};
  if (LOCAL) anchorComments(doc);
  for (const m of doc.querySelectorAll("mark.f")) order.push(m.dataset.f);
  S.located = located;
  S.order = [...new Set(order)];
  applyVisibility();
  positionPins();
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
      : `<span class="dot"></span>Select any text to comment. Open a speech bubble to read its thread.`;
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
  // A finding that needs the author's decision is asked as a grilling question; answer it there.
  const ask = !closed && S.comments.find((c) => c.kind === "question" && c.finding === f.id && c.status !== "resolved");
  if (LOCAL) {
    const qn = ask ? `${ask.grill_round || 1}.${ask.q || ""}` : "";
    actions = closed
      ? `<div class="row"><button class="btn quiet" data-act="reopen" data-f="${esc(f.id)}">Reopen</button></div>`
      : ask
        ? `<div class="row"><button class="btn primary" data-goc="${esc(ask.id)}">${ask.status === "answered" ? `Answer question ${qn}` : `Question ${qn}: ${ask.status === "sent" ? "sent" : "answered"}`}</button><button class="btn quiet" data-act="keep" data-f="${esc(f.id)}">Keep as is</button></div>`
        : `<div class="row"><button class="btn primary" data-act="fix" data-f="${esc(f.id)}">Fix</button><button class="btn" data-act="discuss" data-f="${esc(f.id)}">Discuss</button><button class="btn quiet" data-act="keep" data-f="${esc(f.id)}">Keep as is</button></div>`;
  }
  const askNote = ask ? `<p class="src asked">This needs your decision, so your agent asked it as question ${ask.grill_round || 1}.${ask.q || ""}.</p>` : "";
  return `<article class="card${closed ? " closed" : ""}" id="card-${esc(f.id)}" style="--lc:${lensColor(l)}">
    <h3><span class="id">${esc(f.id)}</span>${esc(l.name)}${f.section ? ` &middot; ${esc(f.section)}` : ""} ${sev}${verdict}${st}</h3>
    ${quote}<p>${esc(f.note)}</p>${sug}${who}${src}${res}${askNote}${actions}</article>`;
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

/* ---------- comments (local): speech-bubble pins and pop-up threads, as in artifact comments ---------- */
const READER = String(BOOT.reader || "").trim();
const AGENT = String(BOOT.agent || "").trim() || "Agent";
const AGENT_LOWER = AGENT === "Agent" ? "your agent" : AGENT;
const STATUS_WORD = { draft: "Draft", sent: "Sent", answered: "Answered", resolved: "Resolved" };
const QUESTION_WORD = { answered: "Your call", draft: "Answered, not sent", sent: "Sent", resolved: "Settled" };
const statusWord = (c) => (c.kind === "question" ? QUESTION_WORD : STATUS_WORD)[c.status];
const lastBy = (c) => c.thread[c.thread.length - 1].by;
const RESULT_WORD = { changed: "Changed", "not-changed": "Not changed", kept: "Kept", question: "Question" };
const svg = (d, extra) => `<svg viewBox="0 0 20 20" aria-hidden="true">${d}${extra || ""}</svg>`;
const ICON = {
  person: svg('<circle cx="10" cy="7" r="3.3" fill="currentColor"/><path d="M3.6 16.8a6.4 6.4 0 0 1 12.8 0z" fill="currentColor"/>'),
  spark: svg('<path d="M10 2.2l1.9 5.1 5.1 1.9-5.1 1.9L10 16.2l-1.9-5.1L3 9.2l5.1-1.9z" fill="currentColor"/>'),
  up: svg('<path d="M10 15.5v-11M5.4 9.1 10 4.5l4.6 4.6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'),
  check: svg('<path d="M4.5 10.5 8 14l7.5-8" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'),
  close: svg('<path d="M5.5 5.5l9 9m0-9-9 9" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>'),
  flame: svg('<path d="M10.2 2.5c.4 2.6-1 4-2.2 5.3C6.8 9.1 5.6 10.5 5.6 12.6A4.4 4.4 0 0 0 10 17a4.4 4.4 0 0 0 4.4-4.4c0-1.9-.9-3.2-1.6-4.1-.2 1.3-.8 2.1-1.6 2.5.5-2.9-.2-6.1-1-8.5z" fill="currentColor"/>'),
  arrow: svg('<path d="M4 10h11m-4-4.5L15.5 10 11 14.5" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'),
};
function initials(name) {
  const p = name.split(/\s+/).filter(Boolean);
  return p.length ? (p[0][0] + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase() : "";
}
function avatar(by) {
  if (by === "agent") return `<span class="av ai" title="${esc(AGENT)}">${ICON.spark}</span>`;
  const i = initials(READER);
  return `<span class="av me" title="${esc(READER || "You")}">${i ? esc(i) : ICON.person}</span>`;
}
function ago(iso) {
  const t = Date.parse(iso);
  if (!t) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
function msgHTML(m) {
  const ai = m.by === "agent";
  const tags = ai ? (m.result && RESULT_WORD[m.result] ? `<span class="pill ${m.result === "changed" ? "fixed" : ""}">${RESULT_WORD[m.result]}</span>` : "")
    + (m.commit ? `<code title="commit">${esc(m.commit.slice(0, 7))}</code>` : "") : "";
  const title = m.title ? `<b class="qt">${esc(m.title)}</b>` : "";
  const rec = m.recommend ? `<div class="rec"><span class="rl">${ICON.arrow}Recommended</span>${esc(m.recommend)}</div>` : "";
  return `<div class="m${ai ? " ai" : ""}">${avatar(m.by)}<div class="meta"><b>${esc(ai ? AGENT : READER || "You")}</b><span>${esc(ago(m.at))}</span>${tags}</div><div class="body">${title}${esc(m.text)}${rec}</div></div>`;
}
function threadHTML(c) {
  const wait = c.status === "sent"
    ? `<div class="m wait">${avatar("agent")}<div class="meta"><span class="dots"><i></i><i></i><i></i></span><span>Sent. Waiting for ${esc(AGENT_LOWER)}</span></div></div>` : "";
  return c.thread.map(msgHTML).join("") + wait;
}
function composerHTML(kind, id) {
  const ph = kind === "new" ? "Add a comment" : kind === "answer" ? "Or answer in your own words" : "Reply";
  const draft = (kind === "new" ? S.newDraft : S.replyDrafts[id]) || "";
  const foot = kind === "new"
    ? `<label class="sendto"><input type="checkbox" checked data-sendto> Send to ${esc(AGENT_LOWER)}</label>`
    : kind === "answer" ? `<span class="note">Answers wait until you send the round</span>`
    : `<span class="note">Replies go to ${esc(AGENT_LOWER)}</span>`;
  return `<form class="cform" data-cform="${kind}" data-c="${esc(id || "")}">
    <div class="cbox"><span class="at">@${esc(AGENT)}</span><textarea rows="1" placeholder="${ph}" aria-label="${ph}" data-ct="${esc(id || "new")}">${esc(draft)}</textarea></div>
    <div class="crow">${foot}<button class="sendb" type="submit" aria-label="Send" title="Send (Enter)"${draft.trim() ? "" : " disabled"}>${ICON.up}</button></div></form>`;
}

/* where each thread sits in the document */
function anchorComments(doc) {
  const heads = [...doc.querySelectorAll("h1,h2,h3,h4,h5,h6")].filter((h) => !h.hidden);
  const mk = (cls, id) => () => { const m = document.createElement("mark"); m.className = cls; if (id) m.dataset.c = id; return m; };
  for (const c of S.comments) {
    const open = S.pop && S.pop.id === c.id;
    if (c.kind === "scan" || (c.status === "resolved" && !S.showResolved && !open)) continue;
    const r = c.quote ? locate(c.quote, c.occurrence) : null;
    if (r) {
      const marks = wrapRange(r, mk(`cm ${c.status}${open ? " active" : ""}`, c.id));
      if (marks.length) { S.cAnchors[c.id] = { marks }; continue; }
    }
    // The text changed (usually because the agent edited it): keep the bubble beside its section heading.
    const want = normStr(c.section).toLowerCase();
    const h = want && heads.find((x) => normStr(x.textContent).toLowerCase() === want);
    if (h) S.cAnchors[c.id] = { heading: h };
  }
  if (S.composing && S.composing.quote) {
    const r = locate(S.composing.quote, S.composing.occurrence);
    const marks = r ? wrapRange(r, mk("cm active new")) : [];
    if (marks.length) S.cAnchors.new = { marks };
  }
}
function anchorRect(a) {
  if (!a) return null;
  if (a.marks && a.marks[0].isConnected) {
    const r = a.marks[0].getClientRects()[0];
    return r ? { left: r.left, top: r.top, bottom: r.bottom, x: r.left, y: r.top } : null;
  }
  if (a.heading && a.heading.isConnected) {
    const rg = document.createRange();
    rg.selectNodeContents(a.heading);
    const rs = rg.getClientRects(), r = rs[rs.length - 1];
    return r ? { left: r.left, top: r.top, bottom: r.bottom, x: r.right + 44, y: r.top + r.height * 0.85 } : null;
  }
  return null;
}
function positionPins() {
  const layer = $("pins");
  if (!LOCAL || !layer) return;
  const base = layer.getBoundingClientRect();
  const placed = [], out = [];
  for (const [id, a] of Object.entries(S.cAnchors)) {
    const r = anchorRect(a);
    if (!r) continue;
    let x = Math.max(r.x - base.left, 30 - base.left), y = r.y - base.top;  // keep the bubble on screen
    while (placed.some((p) => Math.abs(p[0] - x) < 26 && Math.abs(p[1] - y) < 20)) x += 30;
    placed.push([x, y]);
    const c = id === "new" ? null : S.comments.find((k) => k.id === id);
    const last = c ? c.thread[c.thread.length - 1] : null;
    const who = c && last.by === "agent" && c.status !== "resolved" ? "agent" : "user";
    const n = c ? c.thread.length : 0;
    const q = c && c.kind === "question";
    const badge = c && c.status === "sent" ? `<span class="badge wait"></span>` : q && c.status === "answered" ? `<span class="badge q">?</span>` : n > 1 ? `<span class="badge">${n}</span>` : "";
    const label = c ? `${q ? "Question" : "Comment thread"}, ${statusWord(c).toLowerCase()}${n > 1 ? `, ${n} messages` : ""}` : "New comment";
    out.push(`<button type="button" class="pin ${c ? c.status : "new"}${q ? " question" : ""}${S.pop && S.pop.id === id ? " on" : ""}" data-pin="${esc(id)}" style="left:${x.toFixed(1)}px;top:${y.toFixed(1)}px" aria-label="${esc(label)}">${avatar(who)}${badge}</button>`);
  }
  layer.innerHTML = out.join("");
}

/* the pop-up card: a new comment or one thread */
function renderPop() {
  const pop = $("pop");
  if (!LOCAL || !S.pop) { pop.hidden = true; pop.dataset.key = ""; document.body.classList.remove("popopen"); return; }
  const id = S.pop.id;
  const c = id === "new" ? null : S.comments.find((x) => x.id === id);
  if (id !== "new" && !c) { closePop(); return; }
  const q = c && c.kind === "question";
  const mode = !c ? "new" : c.status === "resolved" ? "resolved" : q ? (c.status === "sent" ? "qsent" : lastBy(c) === "agent" ? "ask" : "held")
    : c.status === "draft" ? "draft" : "reply";
  const key = id + ":" + mode;
  if (pop.dataset.key !== key) {
    // Rebuild only when the kind of card changes, so a half-written reply survives live updates.
    pop.dataset.key = key;
    pop.innerHTML = `<div class="pop-h"></div><p class="pop-q"></p><div class="msgs"></div><div class="pop-x"></div>`;
    const x = pop.querySelector(".pop-x");
    if (mode === "new" || mode === "reply") x.innerHTML = composerHTML(mode, c && c.id);
    else if (mode === "ask") x.innerHTML = `<div class="row yesrow"><button class="btn primary" data-cact="yes" data-c="${c.id}">${ICON.check}Yes</button><span class="note">goes with the recommendation</span></div>` + composerHTML("answer", c.id);
    else if (mode === "held") x.innerHTML = `<p class="note held">Saved for this round. Add to it below, or send the round from the bar.</p>` + composerHTML("answer", c.id);
    else if (mode === "qsent") x.innerHTML = "";
    else if (mode === "draft") x.innerHTML = `<div class="row"><button class="btn primary" data-cact="send" data-c="${c.id}">Send to ${esc(AGENT_LOWER)}</button><button class="btn quiet" data-cact="delete" data-c="${c.id}">Delete</button></div>`;
    else x.innerHTML = `<div class="row"><button class="btn" data-cact="reopen" data-c="${c.id}">Reopen</button></div>`;
  }
  const status = c ? `<span class="pill ${c.status}${q ? " q" : ""}">${statusWord(c)}</span>` : "";
  const resolve = c && !q && (c.status === "sent" || c.status === "answered")
    ? `<button class="ib" type="button" data-cact="resolve" data-c="${c.id}" title="Resolve" aria-label="Resolve">${ICON.check}</button>` : "";
  const head = q ? `Question ${c.grill_round || 1}.${c.q || ""}${c.finding ? ` &middot; settles ${esc(c.finding)}` : ""}` : esc($("doc-title").textContent);
  pop.querySelector(".pop-h").innerHTML = `<span class="t">${head}</span>${status}${resolve}<button class="ib" type="button" data-popclose title="Close" aria-label="Close">${ICON.close}</button>`;
  const quote = c ? c.quote : (S.composing || {}).quote;
  const qe = pop.querySelector(".pop-q");
  qe.textContent = quote || (c && c.kind === "fix" ? `Fix ${c.finding}` : "");
  qe.hidden = !qe.textContent;
  const msgs = pop.querySelector(".msgs");
  msgs.innerHTML = c ? threadHTML(c) : "";
  msgs.hidden = !c;
  pop.hidden = false;
  document.body.classList.add("popopen");
  placePop();
}
function placePop() {
  const pop = $("pop");
  if (pop.hidden || !S.pop) return;
  const r = anchorRect(S.cAnchors[S.pop.id]) || S.pop.at;
  if (!r) return;
  const w = pop.offsetWidth, vw = document.documentElement.clientWidth;
  pop.style.left = Math.max(12, Math.min(r.left - 6, vw - w - 12)) + window.scrollX + "px";
  pop.style.top = r.bottom + window.scrollY + 12 + "px";
}
function openPop(id) {
  S.composing = null;
  S.pop = { id };
  anchor();
  renderPop();
}
function closePop() {
  if (!S.pop) return;
  S.pop = null;
  S.composing = null;
  $("pop").hidden = true;
  $("pop").dataset.key = "";
  document.body.classList.remove("popopen");
  anchor();
}
function compose(info) {
  S.composing = { quote: info.quote, occurrence: info.occurrence, section: info.section };
  S.newDraft = info.prefix || "";
  const at = info.rect ? { left: info.rect.left, top: info.rect.top, bottom: info.rect.bottom } : null;
  S.pop = { id: "new", at };
  window.getSelection().removeAllRanges();
  anchor();
  renderPop();
  const r = anchorRect(S.cAnchors.new) || at;
  if (r && (r.top < 70 || r.bottom > window.innerHeight - 300)) { window.scrollBy({ top: r.top - window.innerHeight / 3 }); placePop(); }
  const t = $("pop").querySelector("textarea");
  if (t) { t.focus({ preventScroll: true }); t.selectionStart = t.selectionEnd = t.value.length; syncSend(t); }
}
function syncSend(t) {
  t.style.height = "auto";
  t.style.height = Math.min(t.scrollHeight, 220) + "px";
  const f = t.closest("form");
  if (f) f.querySelector(".sendb").disabled = !t.value.trim();
}
async function submitForm(form) {
  const t = form.querySelector("textarea");
  const text = t.value.trim();
  if (!text) return;
  const b = form.querySelector(".sendb");
  b.disabled = true;
  try {
    if (form.dataset.cform === "new") {
      const send = form.querySelector("[data-sendto]").checked;
      const c = S.composing || {};
      const j = await api("/api/comment", { text, quote: c.quote || "", section: c.section || "", occurrence: c.occurrence || 1, send });
      S.composing = null;
      S.newDraft = "";
      S.pop = { id: j.id, at: S.pop && S.pop.at };
      toast(send ? `Sent to ${AGENT_LOWER}` : "Saved. Send it from its bubble when you are ready.");
    } else {
      const id = form.dataset.c, held = form.dataset.cform === "answer";
      await api(`/api/comment/${id}/reply`, { text, send: !held });
      delete S.replyDrafts[id];
      for (const x of document.querySelectorAll(`textarea[data-ct="${id}"]`)) { x.value = ""; syncSend(x); }
      toast(held ? "Answer saved. Send the round when you are ready." : `Sent to ${AGENT_LOWER}`);
    }
    await poll(true);
  } catch (e) {
    toast("Could not save: " + e.message);
    b.disabled = false;
  }
}

/* grilling: the agent asks a round of questions; answers wait until the reader sends the round */
function renderGrill() {
  if (!LOCAL) return;
  const qs = S.comments.filter((c) => c.kind === "question");
  const rnd = qs.reduce((m, c) => Math.max(m, c.grill_round || 0), 0);
  const cur = qs.filter((c) => (c.grill_round || 0) === rnd && c.status !== "resolved");
  const bar = $("grillbar");
  document.body.classList.toggle("grilling", cur.length > 0);
  if (!cur.length) { bar.hidden = true; return; }
  const done = cur.filter((c) => c.status !== "answered" || lastBy(c) !== "agent").length;
  const next = cur.find((c) => c.status === "answered" && lastBy(c) === "agent");
  const held = cur.filter((c) => c.status === "draft").length;
  bar.hidden = false;
  bar.innerHTML = cur.every((c) => c.status === "sent")
    ? `<span class="dots"><i></i><i></i><i></i></span><span>Round ${rnd} sent. ${esc(AGENT === "Agent" ? "Your agent" : AGENT)} is working out what to ask next.</span>`
    : `<span class="gi">${ICON.flame}</span><b>Round ${rnd}</b><span class="gn">${done} of ${cur.length} answered</span>`
      + (next ? `<button class="btn" type="button" data-goc="${next.id}">Next question</button>` : "")
      + `<button class="btn primary" type="button" id="send-round"${held ? "" : " disabled"}>Send ${held && held < done ? held + " " : ""}answers</button>`;
}

/* the Comments tab: every thread, including ones with no place in the text */
function commentCard(c) {
  const pinned = !!S.cAnchors[c.id];
  const q = c.quote ? `<p class="q"${pinned ? ` data-goc="${esc(c.id)}"` : ""}>&ldquo;${esc(c.quote.length > 200 ? c.quote.slice(0, 199) + "…" : c.quote)}&rdquo;</p>` : "";
  let actions = "";
  if (c.kind === "question") {
    if (c.status === "answered" && lastBy(c) === "agent") actions = `<div class="row yesrow"><button class="btn primary" data-cact="yes" data-c="${c.id}">${ICON.check}Yes</button></div>` + composerHTML("answer", c.id);
    else if (c.status === "draft") actions = `<p class="note held">Saved for this round.</p>`;
  }
  else if (c.status === "draft") actions = `<div class="row"><button class="btn primary" data-cact="send" data-c="${c.id}">Send to ${esc(AGENT_LOWER)}</button><button class="btn quiet" data-cact="delete" data-c="${c.id}">Delete</button></div>`;
  else if (c.status === "answered") actions = composerHTML("reply", c.id) + `<div class="row"><button class="btn quiet" data-cact="resolve" data-c="${c.id}">Resolve</button></div>`;
  else if (c.status === "resolved") actions = `<div class="row"><button class="btn quiet" data-cact="reopen" data-c="${c.id}">Reopen</button></div>`;
  const kind = c.kind === "fix" ? `Fix ${esc(c.finding)}` : c.kind === "scan" ? "Re-review"
    : c.kind === "question" ? `Question ${c.grill_round || 1}.${c.q || ""}` : c.section ? esc(c.section) : "Comment";
  return `<article class="card ccard${c.kind === "question" ? " qcard" : ""}${c.status === "resolved" ? " closed" : ""}" id="cc-${c.id}">
    <h3><span class="id">${kind}</span><span class="pill ${c.status}${c.kind === "question" ? " q" : ""}">${statusWord(c)}</span></h3>${q}<div class="msgs">${threadHTML(c)}</div>${actions}</article>`;
}
function renderComments() {
  if (!LOCAL) return;
  const rank = { sent: 0, answered: 1, draft: 2, resolved: 3 };
  const list = [...S.comments].sort((a, b) => rank[a.status] - rank[b.status] || b.created.localeCompare(a.created));
  const act = document.activeElement;
  const keep = act && act.closest && act.closest("#comments") && act.dataset ? act.dataset.ct : null;
  $("comments").innerHTML = list.length ? list.map(commentCard).join("") : `<p class="empty">No comments yet. Select any text in the document to start one.</p>`;
  if (keep) { const t = $("comments").querySelector(`textarea[data-ct="${keep}"]`); if (t) { t.focus(); t.selectionStart = t.selectionEnd = t.value.length; } }
  for (const t of $("comments").querySelectorAll("textarea")) syncSend(t);
  const drafts = S.comments.filter((c) => c.status === "draft").length;
  $("sendall-row").hidden = drafts < 2;
  $("sendall").textContent = `Send ${drafts} drafts to ${AGENT_LOWER}`;
  const open = S.comments.filter((c) => c.status !== "resolved").length;
  $("n-comments").textContent = open || "";
  $("c-hint").innerHTML = "Select text and choose <b>Comment</b>, or open a speech bubble in the document. Threads with no place in the text, such as Fix requests, live here.";
  $("show-resolved").checked = S.showResolved;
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
function goToThread(id) {
  const a = S.cAnchors[id];
  if (!a) {
    setTab("comments"); openPanel();
    const card = $("cc-" + id);
    if (card) { card.scrollIntoView({ block: "nearest", behavior: "smooth" }); card.classList.remove("flash"); void card.offsetWidth; card.classList.add("flash"); }
    return;
  }
  (a.marks ? a.marks[0] : a.heading).scrollIntoView({ block: "center" });
  openPop(id);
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
  // A click elsewhere in the document closes the card, as in artifact comments (an unsent comment stays open).
  if (S.pop && !e.target.closest("#pop, .pin, mark.cm, #sel") && e.target.closest(".reader, .mast")) {
    const t = $("pop").querySelector("textarea");
    if (!(S.pop.id === "new" && t && t.value.trim())) closePop();
  }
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
  if (t.dataset.pin) { if (S.pop && S.pop.id === t.dataset.pin) closePop(); else if (t.dataset.pin !== "new") openPop(t.dataset.pin); return; }
  if (t.matches("mark.cm")) { if (!String(window.getSelection()) && t.dataset.c) openPop(t.dataset.c); return; }
  if (t.matches("mark.f, .ftag")) { if (!t.classList.contains("hide") && !String(window.getSelection())) goToFinding(t.dataset.f, true); return; }
  if (t.dataset.go) return goToFinding(t.dataset.go, false);
  if (t.dataset.goc) return goToThread(t.dataset.goc);
  if (t.hasAttribute("data-popclose")) return closePop();
  if (!LOCAL) return;
  if (t.dataset.act) {
    const f = S.findings.find((x) => x.id === t.dataset.f);
    if (t.dataset.act === "fix") return act(`/api/finding/${f.id}/fix`, {}, `Sent: fix ${f.id}`);
    if (t.dataset.act === "keep") return act(`/api/finding/${f.id}/keep`, {}, `${f.id} kept as written`);
    if (t.dataset.act === "reopen") return act(`/api/finding/${f.id}/reopen`, {}, `${f.id} reopened`);
    if (t.dataset.act === "discuss") {
      const marks = S.located && S.located[f.id];
      if (marks) marks[0].scrollIntoView({ block: "center" });
      return compose({ quote: marks ? f.quote : "", section: f.section || "", occurrence: f.occurrence || 1, prefix: `About ${f.id}: `, rect: t.getBoundingClientRect() });
    }
  }
  if (t.dataset.cact === "yes") return act(`/api/comment/${t.dataset.c}/reply`, { text: "Yes.", send: false }, "Saved: yes. Send the round when you are ready.");
  if (t.dataset.cact) {
    const id = t.dataset.c;
    if (t.dataset.cact === "delete" && S.pop && S.pop.id === id) closePop();
    return act(`/api/comment/${id}/${t.dataset.cact}`, {}, { send: `Sent to ${AGENT_LOWER}`, resolve: "Resolved", reopen: "Reopened", delete: "Draft deleted" }[t.dataset.cact]);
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
  if (t.id === "sendall") return act("/api/send-all", {}, `Drafts sent to ${AGENT_LOWER}`);
  if (t.id === "send-round") return act("/api/send-all", {}, `Answers sent to ${AGENT_LOWER}`);
});
document.addEventListener("submit", (e) => {
  const f = e.target.closest("form[data-cform]");
  if (f) { e.preventDefault(); submitForm(f); }
});
document.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches("mark.f")) { e.preventDefault(); goToFinding(e.target.dataset.f, true); }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target.matches && e.target.matches("textarea[data-ct]")) {
    e.preventDefault();
    const f = e.target.closest("form");
    if (f) submitForm(f);
  }
  if (e.key === "Escape" && S.pop) { e.preventDefault(); closePop(); }
});
document.addEventListener("input", (e) => {
  const t = e.target;
  if (!t.dataset || !t.dataset.ct) return;
  if (t.dataset.ct === "new") S.newDraft = t.value; else S.replyDrafts[t.dataset.ct] = t.value;
  syncSend(t);
});
document.addEventListener("change", (e) => {
  if (e.target.id !== "show-resolved") return;
  S.showResolved = e.target.checked;
  store.set(storeKey + ":showResolved", S.showResolved);
  anchor(); renderComments();
});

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
  const top = window.scrollY + info.rect.top - b.offsetHeight - 10;
  const left = Math.min(window.scrollX + info.rect.left + info.rect.width / 2 - b.offsetWidth / 2, window.scrollX + document.documentElement.clientWidth - b.offsetWidth - 12);
  b.style.top = Math.max(window.scrollY + 4, top) + "px";
  b.style.left = Math.max(8, left) + "px";
}
document.addEventListener("selectionchange", () => { clearTimeout(placeSelButton.t); placeSelButton.t = setTimeout(placeSelButton, 120); });
$("sel").addEventListener("mousedown", (e) => e.preventDefault());
$("sel").addEventListener("click", () => { if (S.selInfo) compose(S.selInfo); $("sel").hidden = true; });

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
      const fresh = S.comments.filter((c) => c.kind === "question" && before[c.id] === undefined);
      if (fresh.length) toast(`${fresh.length} question${fresh.length === 1 ? "" : "s"} from ${AGENT === "Agent" ? "your agent" : AGENT}. Look for the speech bubbles.`);
      for (const c of S.comments) {
        const last = c.thread[c.thread.length - 1];
        if (before[c.id] !== undefined && c.thread.length > before[c.id] && last.by === "agent") { toast(`${AGENT === "Agent" ? "Your agent" : AGENT} replied`); break; }
      }
    }
  } catch (e) {
    const a = $("agent");
    a.hidden = false; a.className = "agent busy";
    a.innerHTML = `<span class="dot"></span>Lost the connection to the review server. Ask your agent to run <code>aadr.py serve</code> again.`;
  } finally { polling = false; }
}
function renderAll() { renderMast(); renderFindings(); renderComments(); renderLenses(); renderGrill(); renderPop(); }

/* ---------- start ---------- */
const hashTab = { "#review-comments": "comments", "#review-lenses": "lenses" }[location.hash];
if (LOCAL) {
  $("t-comments").hidden = false;
  setDoc(null);
  renderAll();
  poll(true);
  setInterval(() => { if (!document.hidden) poll(false); }, 1500);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(false); });
  const relayout = () => { positionPins(); placePop(); };
  if (window.ResizeObserver) new ResizeObserver(relayout).observe($("doc"));
  window.addEventListener("resize", relayout);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(relayout);
} else {
  S.round = BOOT.round || 0;
  setDoc(null);
  renderAll();
}
if (hashTab && (LOCAL || hashTab !== "comments")) setTab(hashTab);
}

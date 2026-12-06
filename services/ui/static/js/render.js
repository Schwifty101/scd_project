// Pure render functions: data in, HTML string out. No DOM, no fetch (tested with node --test).
export const DIMS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"];

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const num = (x, d = 1) => (typeof x === "number" ? x.toFixed(d) : "-");
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : null);

/** orchestrator result may be a Verdict or {verdict: Verdict, evidence: [...]} */
export function normalize(result) {
  const v = result && typeof result.verdict === "object" ? result.verdict : result || {};
  return { ...v, evidence: v.evidence || (result && result.evidence) || [] };
}

export function badge(label) {
  const cls = { GO: "go", PIVOT: "pivot", "NO-GO": "nogo", INSUFFICIENT_EVIDENCE: "insuf" }[label] || "insuf";
  return `<span class="badge ${cls}">${esc((label || "?").replace("_", " "))}</span>`;
}

export function evidenceLinks(ids, evidence) {
  const byId = Object.fromEntries((evidence || []).map((e) => [e.evidence_id, e]));
  return (ids || [])
    .map((id) => {
      const url = safeUrl(byId[id] && byId[id].url);
      const title = esc((byId[id] && byId[id].quote) || id);
      return url ? `<a class="ev" href="${esc(url)}" target="_blank" rel="noopener" title="${title}">${esc(id)}</a>` : `<span class="ev" title="${title}">${esc(id)}</span>`;
    })
    .join(" ");
}

function gates(v) {
  const g = v.gates || {};
  const rows = Object.keys(g).map((k) => {
    const ok = g[k] === "pass";
    const why = (v.gate_reasons || {})[k];
    return `<li class="${ok ? "pass" : "fail"}"><b>${esc(k)}</b> ${ok ? "pass" : "fail"}${why ? ` - ${esc(why)}` : ""}</li>`;
  });
  return rows.length ? `<h4>Gates</h4><ul class="gates">${rows.join("")}</ul>` : "";
}

function scoresTable(v) {
  const w = v.weights || {};
  const rows = (v.scores || []).map((s) => {
    const dead = s.abstained;
    return `<tr><td>${esc(s.dimension)}</td>
      <td>${dead ? "abstained" : num(s.score)} / 5</td>
      <td>${num(s.confidence, 2)}</td>
      <td>${w[s.dimension] != null ? num(w[s.dimension], 2) : "-"}</td>
      <td>${esc(s.rubric_version || "-")}</td>
      <td>${evidenceLinks(s.evidence_ids, v.evidence) || "<i>none</i>"}<div class="reason">${esc(s.reason)}</div></td>
      <td><button class="challenge" data-dim="${esc(s.dimension)}" data-claim="${esc(s.reason || s.dimension)}" data-ev="${esc((s.evidence_ids || []).join(","))}">Challenge</button></td></tr>`;
  });
  return `<table class="scores"><thead><tr><th>Dimension</th><th>Score</th><th>Conf.</th><th>Weight</th><th>Rubric</th><th>Evidence</th><th></th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
}

function whatIf(v) {
  const items = v.what_would_make_go || [];
  if (!items.length) return "";
  const li = items.map((o, i) => `<li data-change="${esc(JSON.stringify(o))}">${esc(o.change || `${o.dimension}: ${o.from} -> ${o.to}`)}
    ${o.new_verdict ? `<small>(would be ${esc(o.new_verdict)}${o.stable === false ? ", borderline" : ""})</small>` : ""}
    <button class="apply" data-idx="${i}">Apply</button></li>`);
  return `<h4>What would make it GO</h4><ul class="whatif">${li.join("")}</ul>`;
}

export function verdictCard(result, meta = {}) {
  const v = normalize(result);
  const head = `<div class="vhead">${badge(v.verdict)}
    ${v.stability && v.verdict !== "INSUFFICIENT_EVIDENCE" ? `<span class="stab ${v.stability === "STABLE" ? "ok" : "warn"}">${esc(v.stability)}</span>` : ""}
    ${meta.version ? `<span class="ver">v${esc(meta.version)}</span>` : ""}</div>`;
  const attrs = `data-idea="${esc(meta.idea_id || "")}" data-version="${esc(meta.version || "")}"`;
  if (v.verdict === "INSUFFICIENT_EVIDENCE") {
    const miss = (v.missing || []).map((m) => `<li>${esc(m)}</li>`).join("") || "<li>not enough sources</li>";
    return `<section class="card verdict" ${attrs}>${head}<p>Not enough evidence to score this idea. No score is shown rather than a guess.</p>
      <h4>What was missing</h4><ul class="missing">${miss}</ul>${gates(v)}</section>`;
  }
  const thr = v.thresholds && Object.keys(v.thresholds).length ? `<small>thresholds ${esc(JSON.stringify(v.thresholds))}</small>` : "";
  const vers = v.versions && Object.keys(v.versions).length ? `<small>versions: ${esc(Object.entries(v.versions).map(([k, x]) => `${k}=${x}`).join(", "))}</small>` : "";
  return `<section class="card verdict" ${attrs}>${head}
    <p class="overall">Overall <b>${num(v.score, 0)}</b>/100 &middot; confidence <b>${num(v.confidence, 2)}</b></p>
    ${gates(v)}${scoresTable(v)}${whatIf(v)}<div class="meta">${thr} ${vers}</div><div class="challenge-out"></div></section>`;
}

export function challengeResult(res) {
  const out = res.verdict || res.outcome || res.result || "";
  const ok = String(out).toLowerCase() === "defended";
  return `<div class="chal ${ok ? "defended" : "removed"}"><b>${esc(String(out).toLowerCase() || "?")}</b>${res.reason ? ` - ${esc(res.reason)}` : ""}</div>`;
}

export function approvalPrompt(ev) {
  // the orchestrator nests the fields under `detail`; accept a flat event too
  const d = ev.detail && typeof ev.detail === "object" ? ev.detail : {};
  const action = ev.action ?? d.action ?? (typeof ev.detail === "string" ? ev.detail : "next step");
  const cost = [d.cost_usd, ev.cost_usd, ev.spend_usd].find((x) => typeof x === "number");
  const cap = typeof d.cap_usd === "number" ? ` Spent so far $${num(d.spent_usd ?? 0, 3)} of a $${num(d.cap_usd, 2)} cap.` : "";
  return `<div class="prompt approval" data-action="${esc(action)}"><p>Approval needed: <b>${esc(String(action).split("_").join(" "))}</b>
    will cost about <b>$${num(cost, 2)}</b>.${cap}</p><button class="approve">Approve</button> <button class="decline">Decline</button></div>`;
}

export function questionPrompt(ev) {
  const d = ev.detail && typeof ev.detail === "object" ? ev.detail : {};
  const q = ev.question ?? d.question ?? d.message ?? (typeof ev.detail === "string" ? ev.detail : "A clarifying question");
  return `<div class="prompt question"><p>${esc(q)}</p>
    <input class="answer" maxlength="2000" placeholder="Your answer"> <button class="send-answer">Send</button></div>`;
}

export function eventLine(ev) {
  const spend = typeof ev.spend_usd === "number" ? ` <small>$${num(ev.spend_usd, 3)}</small>` : "";
  const d = typeof ev.detail === "string" ? ev.detail : ev.detail ? JSON.stringify(ev.detail).slice(0, 160) : "";
  return `<li class="ev-${esc(ev.type)}"><b>${esc(ev.type)}</b> ${ev.agent ? `<i>${esc(ev.agent)}</i> ` : ""}${esc(d)}${spend}</li>`;
}

export function compareTable(c) {
  const [a, b] = c.ideas;
  const cell = (i, d) => {
    const x = i.dimensions[d];
    return x ? (x.abstained ? "abstained" : `${num(x.score)} <small>(conf ${num(x.confidence, 2)})</small>`) : "-";
  };
  const rows = c.dimensions.map((d) => `<tr><td>${esc(d)}</td><td>${cell(a, d)}</td><td>${cell(b, d)}</td></tr>`).join("");
  return `<table class="compare"><thead><tr><th></th><th>${esc(a.title)}</th><th>${esc(b.title)}</th></tr></thead><tbody>
    <tr><td>Verdict</td><td>${badge(a.verdict)}</td><td>${badge(b.verdict)}</td></tr>
    <tr><td>Overall</td><td>${num(a.score, 0)}</td><td>${num(b.score, 0)}</td></tr>${rows}</tbody></table>`;
}

export function historyList(ideas) {
  if (!ideas.length) return "<p>No ideas yet.</p>";
  return `<ul class="history">${ideas.map((i) => `<li><input type="checkbox" class="pick" value="${esc(i.id)}">
    <a href="#" class="open" data-id="${esc(i.id)}">${esc(i.title)}</a> ${i.verdict ? badge(i.verdict) : ""}
    <small>${esc(i.source)} &middot; ${i.versions || 1} version(s)</small></li>`).join("")}</ul>`;
}

export function rankedList(result) {
  const items = (result && (result.ranked || result.ideas)) || [];
  if (!items.length) return "<p>No ideas survived validation.</p>";
  return `<ol class="ranked">${items.map((it) => {
    const idea = typeof it.idea === "object" && it.idea ? it.idea : it;
    const v = normalize(it);
    return `<li><b>${esc(idea.title || "Idea")}</b> ${badge(v.verdict)} <small>${v.verdict === "INSUFFICIENT_EVIDENCE" ? "" : num(v.score, 0)}</small><div>${esc(idea.pitch || "")}</div></li>`;
  }).join("")}</ol><p>Open them under History.</p>`;
}

/** Incremental SSE parser: returns {events, rest}. */
export function parseSSE(buf) {
  const parts = buf.split("\n\n");
  const rest = parts.pop();
  const events = [];
  for (const p of parts) {
    const data = p.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("\n");
    if (!data) continue;
    try { events.push(JSON.parse(data)); } catch { /* ignore keepalives */ }
  }
  return { events, rest };
}

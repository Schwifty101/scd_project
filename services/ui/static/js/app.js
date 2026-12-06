import { api, loggedIn, setToken, streamEvents } from "./api.js";
import { approvalPrompt, challengeResult, compareTable, eventLine, historyList, questionPrompt, rankedList, verdictCard } from "./render.js";

const $ = (s) => document.querySelector(s);
const show = (id) => document.querySelectorAll("main > section.screen").forEach((s) => (s.hidden = s.id !== id));
const ok = (t) => { $("#msg").className = "ok"; $("#msg").textContent = t; };
const err = (e) => { $("#msg").className = ""; $("#msg").textContent = e.message || String(e); setTimeout(() => ($("#msg").textContent = ""), 6000); };
const guard = (fn) => (...a) => Promise.resolve(fn(...a)).catch(err);

function nav() {
  $("#nav").hidden = !loggedIn();
  if (!loggedIn()) show("auth");
}

// ---- auth
async function auth(path) {
  const r = await api("POST", path, { email: $("#email").value, password: $("#password").value });
  setToken(r.token);
  nav();
  await loadProfile();
  show("discover");
}
$("#login").onclick = guard(() => auth("/auth/login"));
$("#register").onclick = guard(() => auth("/auth/register"));
$("#logout").onclick = () => { setToken(null); nav(); };
document.querySelectorAll("[data-go]").forEach((b) => (b.onclick = guard(async () => {
  show(b.dataset.go);
  if (b.dataset.go === "profile") await loadProfile();
  if (b.dataset.go === "history") await loadHistory();
})));

// ---- profile
const F = ["skills", "interests"];
async function loadProfile() {
  const p = await api("GET", "/profile");
  for (const k of ["hours_per_week", "weeks_available", "team_size", "compute", "goal"]) $("#p_" + k).value = p[k];
  for (const k of F) $("#p_" + k).value = (p[k] || []).join(", ");
}
$("#saveProfile").onclick = guard(async () => {
  const list = (id) => $(id).value.split(",").map((s) => s.trim()).filter(Boolean);
  await api("PUT", "/profile", {
    skills: list("#p_skills"), interests: list("#p_interests"),
    hours_per_week: +$("#p_hours_per_week").value, weeks_available: +$("#p_weeks_available").value,
    team_size: +$("#p_team_size").value, compute: $("#p_compute").value, goal: $("#p_goal").value,
  });
  ok("Profile saved");
});

// ---- runs
let ctx = { idea_id: null, run_id: null, aborter: null };
async function startRun(path, body) {
  const r = await api("POST", path, body);
  ctx = { idea_id: r.idea_id, run_id: r.run_id };
  show("run");
  $("#events").innerHTML = ""; $("#prompts").innerHTML = ""; $("#result").innerHTML = ""; $("#spend").textContent = "$0.000";
  watch(r.run_id, path === "/discover");
}
$("#goDiscover").onclick = guard(() => startRun("/discover", { niche: $("#niche").value }));
$("#goValidate").onclick = guard(() => startRun("/validate", { idea: $("#idea").value }));

async function watch(runId, isDiscover) {
  let spend = 0, finished = false;
  const finish = async () => {
    if (finished) return;
    finished = true;
    const run = await api("GET", `/runs/${runId}`);
    $("#agent").textContent = "done";
    $("#result").innerHTML = isDiscover ? rankedList(run.result) : verdictCard(run.result || {}, { idea_id: ctx.idea_id, version: 1 });
  };
  try {
    await streamEvents(runId, (ev) => {
      if (typeof ev.spend_usd === "number") { spend = Math.max(spend, ev.spend_usd); $("#spend").textContent = "$" + spend.toFixed(3); }
      if (ev.agent) $("#agent").textContent = ev.agent;
      if (ev.type === "approval_required") $("#prompts").insertAdjacentHTML("beforeend", approvalPrompt(ev));
      else if (ev.type === "question") $("#prompts").insertAdjacentHTML("beforeend", questionPrompt(ev));
      else $("#events").insertAdjacentHTML("beforeend", eventLine(ev));
      if (ev.type === "result") finish().catch(err);
    });
    await finish();
  } catch (e) { err(e); }
}

$("#prompts").onclick = guard(async (e) => {
  const box = e.target.closest(".prompt");
  if (!box) return;
  if (e.target.matches(".approve, .decline")) {
    await api("POST", `/runs/${ctx.run_id}/approve`, { decision: e.target.matches(".approve") ? "approve" : "decline", action: box.dataset.action || "" });
    box.remove();
  } else if (e.target.matches(".send-answer")) {
    await api("POST", `/runs/${ctx.run_id}/answer`, { answer: box.querySelector(".answer").value });
    box.remove();
  }
});

// ---- verdict card actions (result panel and history versions share the handler)
async function cardClick(e) {
  const card = e.target.closest(".verdict");
  if (!card) return;
  const idea = card.dataset.idea;
  if (e.target.matches(".challenge")) {
    const d = e.target.dataset;
    const res = await api("POST", `/ideas/${idea}/challenge`, { claim: d.claim, dimension: d.dim, evidence_ids: d.ev ? d.ev.split(",") : [] });
    card.querySelector(".challenge-out").innerHTML = `<b>${d.dim}:</b> ` + challengeResult(res);
  } else if (e.target.matches(".apply")) {
    const res = await api("POST", `/ideas/${idea}/whatif`, { change: JSON.parse(e.target.closest("li").dataset.change) });
    await openIdea(idea);
    ok(`Applied: now version ${res.version}`);
  }
}
$("#result").onclick = guard(cardClick);
$("#versions").onclick = guard(cardClick);

// ---- history / compare
async function loadHistory() {
  $("#ideas").innerHTML = historyList(await api("GET", "/ideas"));
  $("#versions").innerHTML = ""; $("#cmp").innerHTML = "";
}
async function openIdea(id) {
  const vs = await api("GET", `/ideas/${id}/versions`);
  $("#versions").innerHTML = vs.map((v) => `<h4>Version ${v.version}</h4><pre class="idea">${v.text.replace(/</g, "&lt;")}</pre>` + (v.verdict ? verdictCard(v.verdict, { idea_id: id, version: v.version }) : "<p>No verdict yet.</p>")).join("");
  show("history");
}
$("#ideas").onclick = guard((e) => { if (e.target.matches(".open")) { e.preventDefault(); return openIdea(e.target.dataset.id); } });
$("#compare").onclick = guard(async () => {
  const p = [...document.querySelectorAll(".pick:checked")].map((x) => x.value);
  if (p.length !== 2) throw new Error("Tick exactly two ideas");
  $("#cmp").innerHTML = compareTable(await api("GET", `/compare?a=${p[0]}&b=${p[1]}`));
});

nav();
if (loggedIn()) { show("discover"); loadProfile().catch(() => { setToken(null); nav(); }); }

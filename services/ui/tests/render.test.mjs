import test from "node:test";
import assert from "node:assert/strict";
import { approvalPrompt, challengeResult, compareTable, parseSSE, questionPrompt, verdictCard } from "../static/js/render.js";

const dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"];
const scores = dims.map((d) => ({ dimension: d, score: 3.5, confidence: 0.7, evidence_ids: ["c1#c0"], reason: `why ${d}`, rubric_version: "r1" }));
const base = { score: 72, confidence: 0.81, stability: "STABLE", scores, weights: { demand_pain: 0.3 },
  gates: { evidence: "pass", risk: "fail" }, gate_reasons: { risk: "GDPR blocker" },
  evidence: [{ evidence_id: "c1#c0", url: "https://example.com/a", quote: "q" }],
  what_would_make_go: [{ change: "raise feasibility", dimension: "feasibility", from: 3, to: 4, new_verdict: "GO" }] };

test("GO card: badge, gates, six scored rows, evidence link, apply + challenge", () => {
  const h = verdictCard({ ...base, verdict: "GO" }, { idea_id: "i1", version: 1 });
  assert.match(h, /badge go/);
  assert.match(h, /GDPR blocker/);
  assert.equal((h.match(/class="challenge"/g) || []).length, 6);
  assert.match(h, /href="https:\/\/example.com\/a"/);
  assert.match(h, /class="apply"/);
  assert.match(h, /confidence <b>0.81/);
  assert.match(h, /r1/);
});

test("PIVOT and NO-GO badges, borderline stability", () => {
  assert.match(verdictCard({ ...base, verdict: "PIVOT", stability: "BORDERLINE" }), /badge pivot[\s\S]*BORDERLINE/);
  assert.match(verdictCard({ verdict: { ...base, verdict: "NO-GO" } }), /badge nogo/);
});

test("INSUFFICIENT_EVIDENCE shows what is missing and no score guess", () => {
  const h = verdictCard({ verdict: "INSUFFICIENT_EVIDENCE", missing: ["need 3 platforms"], scores });
  assert.match(h, /badge insuf/);
  assert.match(h, /need 3 platforms/);
  assert.doesNotMatch(h, /Overall/);
  assert.doesNotMatch(h, /class="challenge"/);
});

test("escapes html and rejects javascript: urls", () => {
  const h = verdictCard({ ...base, verdict: "GO", scores: [{ ...scores[0], reason: "<script>x</script>", evidence_ids: ["e"] }],
    evidence: [{ evidence_id: "e", url: "javascript:alert(1)" }] });
  assert.doesNotMatch(h, /<script>/);
  assert.doesNotMatch(h, /href="javascript/);
});

test("approval prompt states cost and has Approve/Decline", () => {
  const h = approvalPrompt({ type: "approval_required", action: "fetch 20 pages", cost_usd: 0.4 });
  assert.match(h, /\$0\.40/);
  assert.match(h, /fetch 20 pages/);
  assert.match(h, /class="approve"/);
  assert.match(h, /class="decline"/);
  assert.match(questionPrompt({ detail: "Who is the user?" }), /Who is the user\?/);
});

test("compare table has all six dimensions for both ideas", () => {
  const d = (s) => Object.fromEntries(dims.map((x) => [x, { score: s, confidence: 0.5 }]));
  const h = compareTable({ dimensions: dims, ideas: [
    { title: "A", verdict: "GO", score: 80, dimensions: d(4) }, { title: "B", verdict: "NO-GO", score: 40, dimensions: d(2) }] });
  for (const x of dims) assert.match(h, new RegExp(x));
  assert.match(h, /badge go/);
  assert.match(h, /badge nogo/);
  assert.match(h, /4\.0/);
  assert.match(h, /2\.0/);
});

test("challenge result shows defended / removed", () => {
  assert.match(challengeResult({ verdict: "defended", reason: "supported" }), /defended/);
  assert.match(challengeResult({ verdict: "removed" }), /chal removed/);
});

test("SSE parser handles split chunks", () => {
  let p = parseSSE('data: {"type":"agent"}\n\ndata: {"ty');
  assert.equal(p.events.length, 1);
  p = parseSSE(p.rest + 'pe":"tool"}\n\n');
  assert.equal(p.events[0].type, "tool");
});

test("approval prompt reads nested detail: names the action and states cost and cap (U4)", () => {
  const html = approvalPrompt({ type: "approval_required", detail: { action: "deep_evidence_search", cost_usd: 0.2, spent_usd: 0.012, cap_usd: 0.5 } });
  assert.match(html, /deep evidence search/);
  assert.match(html, /\$0\.20/);
  assert.match(html, /\$0\.50 cap/);
  assert.doesNotMatch(html, /object Object/);
  assert.match(html, /class="approve"/);
  assert.match(html, /class="decline"/);
});

test("INSUFFICIENT_EVIDENCE card shows no stability badge and no score", () => {
  const html = verdictCard({ verdict: "INSUFFICIENT_EVIDENCE", stability: "STABLE", missing: ["need >=3 sources, have 0"] }, { version: 1 });
  assert.doesNotMatch(html, /STABLE/);
  assert.match(html, /What was missing/);
  assert.doesNotMatch(html, /Overall/);
});

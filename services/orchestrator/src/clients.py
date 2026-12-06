"""HTTP implementation of the Clients interface. Every call goes through Http.post/get, which traces the
tool input+output (agentops replay reads these records). Tests inject fakes with the same methods.

Interface (all async, run_id first for tracing):
  rail(run_id, text) validate(run_id, idea, profile, evidence) kb_search(run_id, query, k) niches(run_id)
  ideas(run_id, profile, niche, rounds) skeptic(run_id, idea, evidence) check(run_id, claims)
  verdict(run_id, req) whatif(run_id, req) challenge(run_id, claim, evidence_ids) score(run_id, req)
  gateway_result(run_id, payload)
"""
from __future__ import annotations

import time

import httpx
from idea_common.svc import url

from .machine import trace


class Http:
    def __init__(self, timeout: float = 420):  # machine._attempt enforces the real per-step limit
        self.timeout = timeout
        self.client = httpx.AsyncClient()

    async def _do(self, method: str, svc: str, path: str, run_id: str, agent: str, body):
        t0 = time.time()
        out, err = None, None
        try:
            r = await self.client.request(method, f"{url(svc)}{path}", json=body, timeout=self.timeout)
            r.raise_for_status()
            out = r.json()
            return out
        except Exception as e:  # noqa: BLE001
            err = repr(e)
            raise
        finally:
            trace(run_id, agent, kind="tool_call", tool=f"{svc}{path}", input=body, output=out, error=err,
                  latency_ms=int((time.time() - t0) * 1000))

    def post(self, svc, path, body, run_id="", agent=""):
        return self._do("POST", svc, path, run_id, agent or svc, body)

    def get(self, svc, path, run_id="", agent=""):
        return self._do("GET", svc, path, run_id, agent or svc, None)


class HttpClients:
    def __init__(self, timeout: float = 420):
        self.http = Http(timeout)

    def rail(self, run_id, text):
        return self.http.post("CRITIC_URL", "/rail", {"text": text}, run_id, "critic")

    def validate(self, run_id, idea, profile, evidence=None):
        return self.http.post("VALIDATORS_URL", "/validate", {"run_id": run_id, "idea": idea, "profile": profile,
                                                              "evidence": evidence}, run_id, "validators")

    def kb_search(self, run_id, query, k=8):
        return self.http.post("KB_URL", "/search", {"query": query, "k": k}, run_id, "kb")

    def niches(self, run_id):
        return self.http.get("ANALYST_URL", "/niches", run_id, "analyst")

    def ideas(self, run_id, profile, niche, rounds=3):
        return self.http.post("IDEATION_URL", "/ideas", {"run_id": run_id, "profile": profile, "niche": niche or None,
                                                         "rounds": rounds}, run_id, "ideation")

    def skeptic(self, run_id, idea, evidence):
        if isinstance(idea, str):  # ideation /skeptic wants {title, pitch}
            idea = {"title": idea[:80], "pitch": idea}
        return self.http.post("IDEATION_URL", "/skeptic", {"run_id": run_id, "idea": idea, "evidence": evidence}, run_id, "ideation")

    def check(self, run_id, claims):
        return self.http.post("CRITIC_URL", "/check", {"claims": claims}, run_id, "critic")

    def verdict(self, run_id, req):
        return self.http.post("VERDICT_URL", "/verdict", req, run_id, "verdict")

    def whatif(self, run_id, req):
        return self.http.post("VERDICT_URL", "/whatif", {"request": req}, run_id, "verdict")

    def challenge(self, run_id, claim, evidence_ids):
        return self.http.post("CRITIC_URL", "/challenge", {"run_id": run_id, "claim": claim, "evidence_ids": evidence_ids},
                              run_id, "critic")

    def score(self, run_id, req):
        return self.http.post("SCORER_URL", "/score", req, run_id, "scorer")

    def gateway_result(self, run_id, payload):
        return self.http.post("GATEWAY_URL", "/internal/results", payload, run_id, "gateway")

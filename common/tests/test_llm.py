import json

import httpx
import respx

from idea_common import llm

URL = "https://api.groq.com/openai/v1/chat/completions"
OK = {"choices": [{"message": {"content": '{"score": 3}'}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def test_backend_selection(monkeypatch):
    for k in ("LLM_BACKEND", "GROQ_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert llm.backend() == "stub"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert llm.backend() == "anthropic"
    monkeypatch.setenv("GROQ_API_KEY", "x")
    assert llm.backend() == "groq" and llm.model_name() == "openai/gpt-oss-20b"
    monkeypatch.setenv("LLM_BACKEND", "stub")  # explicit choice wins
    assert llm.backend() == "stub"


@respx.mock
def test_groq_call_and_429_retry(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    route = respx.post(URL).mock(side_effect=[httpx.Response(429, headers={"retry-after": "1"}), httpx.Response(200, json=OK)])
    assert json.loads(llm.complete("sys", "usr")) == {"score": 3}
    assert route.call_count == 2  # first 429 -> next model immediately, no sleep needed
    assert len({json.loads(c.request.content)["model"] for c in route.calls}) == 2
    assert route.calls[-1].request.headers["authorization"] == "Bearer k"


@respx.mock
def test_groq_failure_raises(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    respx.post(URL).mock(return_value=httpx.Response(500))
    try:
        llm.complete("s", "u")
        raise AssertionError("expected RuntimeError")
    except RuntimeError:
        pass


def test_price_follows_backend(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "stub")
    assert llm.price()["out"] == 0
    monkeypatch.setenv("LLM_BACKEND", "groq")
    assert llm.price()["out"] > 0


def test_agent_model_affinity(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "groq")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert llm.model_name("scorer") == llm.model_name("scorer")
    assert {llm.model_name(a) for a in ("a", "b", "c", "d", "e", "f")} == set(llm.groq_models())
    monkeypatch.setenv("LLM_MODEL", "x/y")
    assert llm.model_name("scorer") == "x/y"


@respx.mock
def test_proxy_backend_uses_tool_layer_and_falls_back_to_stub(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "proxy")
    monkeypatch.setenv("TOOLS_URL", "http://tools:8000")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)  # agents never hold the key
    route = respx.post("http://tools:8000/llm").mock(return_value=httpx.Response(200, json={
        "backend": "groq", "text": '{"a": 1}', "tokens_in": 4, "tokens_out": 2, "model": "m"}))
    assert llm.complete("s", "u", agent="x", stub={"a": 0}) == '{"a": 1}'
    assert json.loads(route.calls[0].request.content)["agent"] == "x"
    route.mock(return_value=httpx.Response(200, json={"backend": "stub"}))  # tool layer has no key
    assert json.loads(llm.complete("s", "u", stub={"a": 0})) == {"a": 0}
    route.mock(return_value=httpx.Response(502))
    try:
        llm.complete("s", "u")
        raise AssertionError("expected RuntimeError")
    except RuntimeError:
        pass

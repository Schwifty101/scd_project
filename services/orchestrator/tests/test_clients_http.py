"""Regression: orchestrator->ideation /skeptic must send idea as an object (was a bare string -> 422)."""
import asyncio
import json

import httpx

from src.clients import HttpClients


def test_skeptic_wraps_string_idea():
    seen = {}

    def handler(req: httpx.Request):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"objections": []})

    c = HttpClients()
    c.http.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    asyncio.run(c.skeptic("r1", "a cli for x", []))
    assert seen["idea"] == {"title": "a cli for x", "pitch": "a cli for x"}

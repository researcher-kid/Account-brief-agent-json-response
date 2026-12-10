import asyncio

import httpx

from agent_server import foundry_auth


def test_entra_not_configured_by_default(monkeypatch):
    for k in ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    assert not foundry_auth.entra_configured()


def test_bearer_token_injected_and_cached(monkeypatch):
    monkeypatch.setenv("AZURE_TENANT_ID", "t")
    monkeypatch.setenv("AZURE_CLIENT_ID", "c")
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "s")
    calls = []

    class FakeClient:
        def __init__(self, *a, **k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): ...
        async def post(self, url, data=None):
            calls.append(url)
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})

    monkeypatch.setattr(foundry_auth.httpx, "AsyncClient", FakeClient)
    auth = foundry_auth.EntraTokenAuth()

    async def run():
        for _ in range(2):
            req = httpx.Request("POST", "https://x/openai/v1/responses")
            await auth.async_auth_flow(req).__anext__()
            assert req.headers["Authorization"] == "Bearer tok"

    asyncio.run(run())
    assert len(calls) == 1 and calls[0].endswith("/t/oauth2/v2.0/token")

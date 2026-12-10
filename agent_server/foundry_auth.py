"""Authentication for an Azure OpenAI / Azure AI Foundry model deployment.

The model may live in a different Azure resource group (or subscription) than Azure
Databricks. That does not matter to the data plane: the agent calls the deployment's endpoint
URL directly, so only the URL, the credential, and network reachability are needed.

Two credential modes (chosen by environment variables):

* API key  (default): ``FOUNDRY_API_KEY`` -- stored in a Databricks secret scope.
* Microsoft Entra ID (recommended when keys are disabled by policy): set ``AZURE_TENANT_ID``,
  ``AZURE_CLIENT_ID`` and ``AZURE_CLIENT_SECRET``. The service principal needs the
  "Cognitive Services OpenAI User" role on the model resource. Role assignments are made at
  the resource's own scope, so the other resource group is not an obstacle.

Implemented with httpx only (already installed) so no extra dependency is required.
"""

import asyncio
import os
import time

import httpx

_SCOPE = "https://cognitiveservices.azure.com/.default"
_REFRESH_MARGIN_S = 300


def entra_configured() -> bool:
    return all(os.getenv(k) for k in ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET"))


class EntraTokenAuth(httpx.Auth):
    """Injects a cached, auto-refreshed Entra bearer token on every request."""

    def __init__(self) -> None:
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def _refresh(self) -> str:
        async with self._lock:
            if self._token and time.time() < self._expires_at - _REFRESH_MARGIN_S:
                return self._token
            authority = os.getenv("AZURE_AUTHORITY_HOST", "https://login.microsoftonline.com")
            url = f"{authority.rstrip('/')}/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token"
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": os.environ["AZURE_CLIENT_ID"],
                        "client_secret": os.environ["AZURE_CLIENT_SECRET"],
                        "scope": _SCOPE,
                    },
                )
            if resp.status_code != 200:
                # Never include the response body or credentials in the message.
                raise RuntimeError(f"Entra token request failed (HTTP {resp.status_code})")
            body = resp.json()
            self._token = body["access_token"]
            self._expires_at = time.time() + int(body.get("expires_in", 3600))
            return self._token

    async def async_auth_flow(self, request: httpx.Request):
        request.headers["Authorization"] = f"Bearer {await self._refresh()}"
        yield request

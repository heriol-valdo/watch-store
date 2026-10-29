"""Jeton court du compte technique (service_account), obtenu auprès d'Auth et mis en cache."""
import time

import httpx


class ServiceTokenProvider:
    def __init__(self, auth_url: str, client_id: str, api_key: str, margin_s: int = 60):
        self.auth_url, self.client_id, self.api_key, self.margin = auth_url, client_id, api_key, margin_s
        self._token, self._exp = None, 0.0

    async def __call__(self) -> str:
        if not self._token or time.time() > self._exp - self.margin:
            async with httpx.AsyncClient(timeout=3.0) as c:
                r = await c.post(f"{self.auth_url}/v1/auth/token", json={"client_id": self.client_id, "api_key": self.api_key})
                r.raise_for_status()
                data = r.json()
            self._token, self._exp = data["access_token"], time.time() + data["expires_in"]
        return self._token

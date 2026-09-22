"""Thin REST client for Bonita BPM.

Auth: bonita uses form-login then a cookie. We cache the cookie per process.
Failures are surfaced as BonitaError so callers can degrade gracefully.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)


class BonitaError(Exception):
    pass


@dataclass
class BonitaClient:
    base_url: str = ""
    username: str = ""
    password: str = ""
    timeout: float = 10.0
    _cookie: str = ""
    _client: httpx.Client | None = None

    def __post_init__(self) -> None:
        self.base_url = self.base_url or settings.BONITA_URL
        self.username = self.username or settings.BONITA_USERNAME
        self.password = self.password or settings.BONITA_PASSWORD
        self.timeout = self.timeout or settings.BONITA_TIMEOUT_SECONDS
        self._client = httpx.Client(base_url=self.base_url, timeout=self.timeout)

    def close(self) -> None:
        if self._client:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    # --- auth ----------------------------------------------------------
    def _login(self) -> None:
        # Bonita logbook endpoint. The CSRF preflight sets X-Bonita-API-Token.
        url = "/API/system/session"
        # Step 1: preflight for CSRF
        r = self._client.get(url)  # type: ignore[union-attr]
        r.raise_for_status()
        csrf = r.headers.get("X-Bonita-API-Token", "")
        # Step 2: login
        r = self._client.post(
            url,
            json={"username": self.username, "password": self.password},
            headers={"X-Bonita-API-Token": csrf, "Content-Type": "application/json"},
        )
        if r.status_code != 200:
            raise BonitaError(f"Bonita login failed: {r.status_code} {r.text}")
        self._cookie = r.cookies.get("JSESSIONID", "")
        if not self._cookie:
            # fallback: use Set-Cookie header directly
            self._cookie = r.headers.get("Set-Cookie", "").split(";", 1)[0]

    def _headers(self) -> dict[str, str]:
        return {
            "X-Bonita-API-Token": self._get_csrf_token(),
            "Cookie": self._cookie,
            "Content-Type": "application/json",
        }

    def _get_csrf_token(self) -> str:
        if not self._cookie:
            self._login()
        r = self._client.get("/API/system/session")  # type: ignore[union-attr]
        return r.headers.get("X-Bonita-API-Token", "")

    # --- operations ----------------------------------------------------
    def start_process(self, process_id: str, variables: dict) -> str:
        """Start a new case of `process_id`. Returns the caseId."""
        url = f"/API/bpm/process/{process_id}/instantiation"
        # Bonita expects {"variables": [{"name": k, "value": v}, ...]}
        payload = {"variables": [{"name": k, "value": v} for k, v in variables.items()]}
        r = self._client.post(  # type: ignore[union-attr]
            url,
            json=payload,
            headers=self._headers(),
        )
        if r.status_code not in (200, 201):
            raise BonitaError(f"start_process {process_id} failed: {r.status_code} {r.text}")
        case = r.json()
        case_id = str(case.get("caseId") or case.get("id") or "")
        if not case_id:
            raise BonitaError(f"start_process: no caseId in response: {r.text}")
        return case_id

    def get_case_status(self, case_id: str) -> dict:
        url = f"/API/bpm/case/{case_id}"
        r = self._client.get(url, headers=self._headers())  # type: ignore[union-attr]
        r.raise_for_status()
        return r.json()

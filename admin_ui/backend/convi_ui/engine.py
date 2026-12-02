# Developed By Ernest Manamela
"""Bounded HTTP client for the loopback engine admin API.

The Admin UI backend is the only component that talks to the engine admin API.
It authenticates with the same operator credentials and never forwards a
browser-supplied ``Authorization`` header.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx

__all__ = ["AdminApiClient", "EngineUnavailable", "basic_auth_header"]


class EngineUnavailable(RuntimeError):
    """The engine admin API could not be reached or timed out."""


def basic_auth_header(user: str, password: str) -> str:
    """Return a Basic Authorization header value without logging the secret."""
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


class AdminApiClient:
    """Small wrapper around one engine admin API base URL."""

    def __init__(
        self,
        base_url: str,
        user: str,
        password: str,
        *,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            headers={"Authorization": basic_auth_header(user, password)},
        )

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: list[tuple[str, str]] | None = None,
        content: bytes | None = None,
        json: Any = None,
    ) -> httpx.Response:
        try:
            return await self._client.request(
                method,
                path,
                params=params,
                content=content,
                json=json,
            )
        except httpx.HTTPError as exc:
            raise EngineUnavailable("The engine admin API is unreachable") from exc

    async def aclose(self) -> None:
        await self._client.aclose()

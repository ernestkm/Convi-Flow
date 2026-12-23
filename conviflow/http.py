# Developed By Ernest Manamela
"""Small HTTP client abstraction used by Convi-Flow providers."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Mapping, Protocol

from .errors import ProviderError

_SECRET_QUERY_RE = re.compile(r"([?&](?:api_key|key|token)=)[^&#]+", re.IGNORECASE)


def redact_url(url: str) -> str:
    """Remove query credentials from a URL before logging it."""
    return _SECRET_QUERY_RE.sub(r"\1<redacted>", url)


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


class HttpClient(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = 30.0,
    ) -> HttpResponse:
        ...


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so a fixed URL cannot pivot to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


class UrllibHttpClient:
    """Minimal stdlib HTTP client with bounded response size."""

    def __init__(
        self,
        max_response_bytes: int = 16 * 1024 * 1024,
        *,
        allow_redirects: bool = True,
    ) -> None:
        self.max_response_bytes = max_response_bytes
        self._opener = (
            None
            if allow_redirects
            else urllib.request.build_opener(_NoRedirectHandler())
        )

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = 30.0,
    ) -> HttpResponse:
        request = urllib.request.Request(url, data=body, headers=dict(headers or {}), method=method.upper())
        open_url = (
            urllib.request.urlopen
            if self._opener is None
            else self._opener.open
        )
        try:
            with open_url(request, timeout=timeout) as response:
                payload = response.read(self.max_response_bytes + 1)
                if len(payload) > self.max_response_bytes:
                    raise ProviderError("Upstream response exceeded the configured size limit")
                return HttpResponse(
                    status=int(response.status),
                    headers={key.lower(): value for key, value in response.headers.items()},
                    body=payload,
                )
        except urllib.error.HTTPError as exc:
            raw_detail = exc.read(1024)
            detail = (
                raw_detail.decode("utf-8", "replace")
                if isinstance(raw_detail, bytes)
                else str(raw_detail)
            ).strip()
            raise ProviderError(
                f"Upstream HTTP {exc.code} from {redact_url(url)}: {detail[:300]}"
            ) from exc
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                f"Upstream request to {redact_url(url)} failed: {type(exc).__name__}"
            ) from exc


def json_response(response: HttpResponse) -> dict:
    try:
        value = json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderError("Upstream returned invalid JSON") from exc
    if not isinstance(value, dict):
        raise ProviderError("Upstream returned a JSON value that was not an object")
    return value


def append_query(url: str, key: str, value: str) -> str:
    separator = "&" if urllib.parse.urlparse(url).query else "?"
    return f"{url}{separator}{urllib.parse.urlencode({key: value})}"

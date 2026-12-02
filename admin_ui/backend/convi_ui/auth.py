# Developed By Ernest Manamela
"""Session cookies, credential checks, and bounded login throttling."""

from __future__ import annotations

import hmac
import threading
import time
from collections import OrderedDict, deque
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE = "convi_flow_session"
SESSION_SALT = "convi-flow-admin-session"

__all__ = [
    "SESSION_COOKIE",
    "LoginThrottle",
    "SessionManager",
    "credentials_match",
]


def credentials_match(
    username: str,
    password: str,
    expected_user: str,
    expected_password: str,
) -> bool:
    """Compare credentials in constant time, without raising on odd input."""
    user_ok = hmac.compare_digest(
        (username or "").encode("utf-8"), expected_user.encode("utf-8")
    )
    password_ok = hmac.compare_digest(
        (password or "").encode("utf-8"), expected_password.encode("utf-8")
    )
    return user_ok and password_ok


class SessionManager:
    """Issue and verify signed, expiring session cookies."""

    def __init__(
        self,
        secret: str,
        max_age_sec: int,
        *,
        secure: bool = False,
        cookie_name: str = SESSION_COOKIE,
    ) -> None:
        self._serializer = URLSafeTimedSerializer(secret, salt=SESSION_SALT)
        self.max_age_sec = max_age_sec
        self.secure = secure
        self.cookie_name = cookie_name

    def issue(self, user: str) -> str:
        return self._serializer.dumps({"user": user})

    def verify(self, token: str | None) -> str | None:
        if not token:
            return None
        try:
            payload: Any = self._serializer.loads(token, max_age=self.max_age_sec)
        except (BadSignature, SignatureExpired):
            return None
        if not isinstance(payload, dict):
            return None
        user = payload.get("user")
        return user if isinstance(user, str) and user else None

    def cookie_settings(self, *, max_age: int | None = None) -> dict[str, Any]:
        return {
            "key": self.cookie_name,
            "httponly": True,
            "samesite": "lax",
            "secure": self.secure,
            "path": "/",
            "max_age": self.max_age_sec if max_age is None else max_age,
        }


class LoginThrottle:
    """Small bounded failure counter keyed by client address."""

    def __init__(
        self,
        *,
        max_failures: int = 5,
        window_sec: int = 15 * 60,
        lockout_sec: int = 15 * 60,
        max_keys: int = 1024,
        clock=time.monotonic,
    ) -> None:
        self._max_failures = max(1, max_failures)
        self._window_sec = max(1, window_sec)
        self._lockout_sec = max(1, lockout_sec)
        self._max_keys = max(1, max_keys)
        self._clock = clock
        self._failures: OrderedDict[str, deque[float]] = OrderedDict()
        self._locked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        for key, until in list(self._locked_until.items()):
            if until <= now:
                self._locked_until.pop(key, None)
        for key, attempts in list(self._failures.items()):
            while attempts and attempts[0] <= now - self._window_sec:
                attempts.popleft()
            if not attempts:
                self._failures.pop(key, None)
        while len(self._failures) > self._max_keys:
            self._failures.popitem(last=False)

    def retry_after(self, key: str) -> int:
        now = self._clock()
        with self._lock:
            self._prune(now)
            until = self._locked_until.get(key)
            if until is None:
                return 0
            return max(1, int(until - now + 0.999))

    def record_failure(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            self._prune(now)
            attempts = self._failures.setdefault(key, deque())
            attempts.append(now)
            if len(attempts) >= self._max_failures:
                self._locked_until[key] = now + self._lockout_sec
                attempts.clear()

    def record_success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

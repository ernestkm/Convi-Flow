# Developed By Ernest Manamela
"""Tests for credential checks, session cookies, and login throttling."""

from __future__ import annotations

from convi_ui.auth import LoginThrottle, SessionManager, credentials_match


def test_credentials_match_is_exact() -> None:
    assert credentials_match("operator", "synthetic", "operator", "synthetic")
    assert not credentials_match("operator", "wrong", "operator", "synthetic")
    assert not credentials_match("other", "synthetic", "operator", "synthetic")
    assert not credentials_match("", "", "operator", "synthetic")


def test_session_round_trip_and_tamper_rejection() -> None:
    manager = SessionManager("synthetic-secret", 60)
    token = manager.issue("operator")
    assert manager.verify(token) == "operator"
    assert manager.verify(token + "x") is None
    assert manager.verify(None) is None
    assert manager.verify("") is None


def test_session_rejects_replayed_token_after_expiry() -> None:
    manager = SessionManager("synthetic-secret", 60)
    token = manager.issue("operator")
    # A different secret cannot validate the token.
    other = SessionManager("another-secret", 60)
    assert other.verify(token) is None
    # Expiry is enforced against the signature timestamp.
    expired = SessionManager("synthetic-secret", -1)
    assert expired.verify(token) is None


def test_cookie_settings_are_hardened() -> None:
    manager = SessionManager("synthetic-secret", 120, secure=True)
    settings = manager.cookie_settings()
    assert settings["key"] == manager.cookie_name
    assert settings["httponly"] is True
    assert settings["samesite"] == "lax"
    assert settings["secure"] is True
    assert settings["path"] == "/"
    assert settings["max_age"] == 120


def test_throttle_locks_after_bounded_failures() -> None:
    clock = [1000.0]
    throttle = LoginThrottle(
        max_failures=3, window_sec=60, lockout_sec=60, clock=lambda: clock[0]
    )
    assert throttle.retry_after("client") == 0
    for _ in range(3):
        throttle.record_failure("client")
    retry_after = throttle.retry_after("client")
    assert retry_after > 0
    assert retry_after <= 60
    # Other clients are unaffected.
    assert throttle.retry_after("other") == 0
    # Lockout expires with the clock.
    clock[0] += 61
    assert throttle.retry_after("client") == 0


def test_throttle_success_clears_failures() -> None:
    throttle = LoginThrottle(max_failures=2)
    throttle.record_failure("client")
    throttle.record_success("client")
    throttle.record_failure("client")
    assert throttle.retry_after("client") == 0


def test_throttle_prunes_old_failures_and_bounds_keys() -> None:
    clock = [1000.0]
    throttle = LoginThrottle(
        max_failures=5, window_sec=10, max_keys=2, clock=lambda: clock[0]
    )
    throttle.record_failure("a")
    clock[0] += 11
    throttle.record_failure("a")
    # The stale window entry was pruned, so one fresh failure is not a lockout.
    assert throttle.retry_after("a") == 0
    for key in ("a", "b", "c", "d"):
        throttle.record_failure(key)
    # Pruning on the next lookup bounds the tracked key set.
    throttle.retry_after("unrelated")
    assert len(throttle._failures) <= 2

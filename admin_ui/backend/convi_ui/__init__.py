# Developed By Ernest Manamela
"""Convi-Flow Admin UI backend package.

The package serves the built operator console, authenticates the operator with
a signed session cookie, and brokers requests to the loopback-only engine admin
API. It never stores or returns secret values.
"""

__all__ = ["create_app"]

__version__ = "0.1.0"


def create_app(*args, **kwargs):  # pragma: no cover - thin re-export
    """Create the FastAPI application (see :mod:`convi_ui.main`)."""
    from .main import create_app as factory

    return factory(*args, **kwargs)

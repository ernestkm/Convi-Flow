# Developed By Ernest Manamela
"""Process entry point for the Convi-Flow Admin UI backend."""

from __future__ import annotations

import logging
import sys

from .main import create_app
from .settings import UiConfigError, UiSettings

LOGGER = logging.getLogger("convi_ui")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        settings = UiSettings.from_env()
    except UiConfigError as exc:
        LOGGER.error("Admin UI backend cannot start: %s", exc)
        return 2

    import uvicorn

    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level="info",
        access_log=False,
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - process entry point
    sys.exit(main())

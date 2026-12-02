# Developed By Ernest Manamela
"""Read and atomically replace the engine configuration file.

The engine container mounts its runtime configuration read-only. The Admin UI
backend owns the write side instead: it mounts the same file read-write, writes
a validated replacement atomically, then asks the engine to restart so the new
configuration takes effect.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

MAX_CONFIG_BYTES = 256 * 1024
DEFAULT_FILE_MODE = 0o640


class ConfigStoreError(RuntimeError):
    """The configuration file cannot be read or replaced safely."""


class ConfigStore:
    """Bound, UTF-8, atomic file store for one YAML configuration file."""

    def __init__(self, path: str | Path, *, max_bytes: int = MAX_CONFIG_BYTES) -> None:
        self.path = Path(path)
        self.max_bytes = max(1, min(max_bytes, MAX_CONFIG_BYTES))

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    def writable(self) -> bool:
        return self.exists and os.access(self.path, os.W_OK)

    def read(self) -> str:
        """Return the current configuration text without following surprises."""
        try:
            raw = self.path.read_bytes()
        except OSError as exc:
            raise ConfigStoreError(f"Cannot read configuration file: {exc.strerror or exc}") from exc
        if len(raw) > self.max_bytes:
            raise ConfigStoreError("Configuration file is larger than the allowed size")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConfigStoreError("Configuration file is not valid UTF-8") from exc

    def _existing_mode(self) -> int:
        try:
            return self.path.stat().st_mode & 0o777
        except OSError:
            return DEFAULT_FILE_MODE

    def write_atomic(self, text: str) -> None:
        """Replace the file atomically after bounded, UTF-8 validation."""
        if not isinstance(text, str):
            raise ConfigStoreError("Configuration content must be text")
        encoded = text.encode("utf-8")
        if len(encoded) > self.max_bytes:
            raise ConfigStoreError("Configuration content is larger than the allowed size")
        parent = self.path.parent
        if not parent.is_dir():
            raise ConfigStoreError("Configuration directory does not exist")

        mode = self._existing_mode()
        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=parent,
                prefix=".convi-flow-config-",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary_path = handle.name
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary_path, mode)
            os.replace(temporary_path, self.path)
            temporary_path = None
            try:
                directory_fd = os.open(parent, os.O_RDONLY)
            except OSError:
                return
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError as exc:
            raise ConfigStoreError(f"Cannot write configuration file: {exc.strerror or exc}") from exc
        finally:
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass


__all__ = ["ConfigStore", "ConfigStoreError", "MAX_CONFIG_BYTES"]
